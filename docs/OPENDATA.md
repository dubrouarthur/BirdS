# Données ouvertes dans Bird

Bird répond avec la donnée officielle elle-même, sourcée et sous licence, dans une fiche conçue pour elle : jours
fériés et jours ouvrés, fiche Wikipédia, séries statistiques officielles en graphique, appels d'offres publics,
publications scientifiques, communes et adresses. Toutes les sources sont **sans clé**, ouvertes et compatibles avec
l'usage d'un assistant ; le navigateur n'en contacte aucune (CSP stricte) : tout passe côté serveur par le garde-fou
réseau.

## Ce que Bird sait faire

| Fiche | Outil (module du catalogue) | Exemples | Sources | Licence affichée |
| --- | --- | --- | --- | --- |
| **Calendrier** : mois avec grille, année, jour, échéance « J+n ouvrés » | `work_calendar` | « jours fériés de mai 2027 », « J+30 ouvrés à partir du 3 décembre », « public holidays in Germany in 2027 » | calendrier.api.gouv.fr (métropole, Alsace-Moselle, DOM) ; Nager.Date (autres pays) | Licence Ouverte 2.0 ; MIT (données Nager.Date) |
| **Vacances scolaires** : périodes par zone, reprise des cours, jours ouvrés à poser, export `.ics` (aussi pour les jours fériés) | `work_calendar` (`school`) | « vacances de février zone B », « vacances scolaires 2026-2027 », « prochaines vacances scolaires à Rennes » | data.education.gouv.fr, jeu `fr-en-calendrier-scolaire` (ministère de l'Éducation nationale) | Licence Ouverte 2.0 |
| **Fiche** (organisation, pays, ville, lieu) | `lookup_entity` | « c'est quoi l'OCDE ? », « fiche Wikipédia du Portugal » | Wikipédia (résumé REST), Wikidata (faits), Wikimedia Commons (auteur et licence de l'image) | CC BY-SA 4.0 (extrait), CC0 (faits), licence de l'image |
| **Graphique d'une série officielle** | `get_statistics` | « le chômage en France et en Allemagne depuis 2015 », « population de Roubaix depuis 1968 » | Eurostat (chômage, inflation, électricité), Banque mondiale (PIB, croissance, population, exportations), Insee Melodi (populations communales, créations d'entreprises) | Eurostat (réutilisation avec mention), CC BY 4.0, Licence Ouverte 2.0 |
| **Appels d'offres** | `find_tenders` | « appels d'offres nettoyage de locaux dans le Nord » | BOAMP (DILA, Opendatasoft v2.1) | Licence Ouverte 2.0 |
| **Publications** | `find_papers` | « articles les plus cités sur le deep learning », « vérifie ce DOI 10.1038/nature14539 » | OpenAlex (recherche), Crossref (DOI) | CC0 ; métadonnées libres Crossref |
| **Commune / adresse** | `find_commune` | « code postal de Roubaix », « normalise l'adresse 8 bd du port 95000 cergy » | geo.api.gouv.fr ; Base Adresse Nationale (Géoplateforme IGN) | Licence Ouverte 2.0 |
| **Eau du robinet** : dernier contrôle sanitaire, verdict officiel, résultats clés et limites, 12 mois de prélèvements, réseau | `water_quality` (famille `water`) | « l'eau du robinet est-elle potable à Lille ? », « nitrates dans l'eau de Quimper », « tap water quality in Lyon » | Hub'Eau, qualité de l'eau potable (contrôle sanitaire des ARS, ministère de la Santé) ; geo.api.gouv.fr | Licence Ouverte 2.0 |
| **Énergie maintenant** (« L'heure verte ») : intensité carbone du mix électrique national, verdict par rapport à la semaine, mix par source, 24 h mesurées puis estimées, créneau plus vert estimé | `energy_now` (famille `energy`) | « l'électricité est-elle verte en ce moment ? », « quand lancer ma machine ce soir ? », « is the French grid green right now? » | RTE éCO2mix, données nationales temps réel (ODRÉ, jeu `eco2mix-national-tr`) | Licence Ouverte 2.0 |
| **Qualité de l'air et pollens** : indice européen dit en mots, polluant dominant, PM2,5, PM10, NO₂, O₃, 24 prochaines heures, 4 jours, pollens (Europe) | `air_quality` (famille `air`) | « qualité de l'air à Lyon », « pollens à Nantes cette semaine », « air quality in Berlin today » | Open-Meteo Air Quality API (prévisions CAMS, Copernicus) ; géocodeur de Bird | CC BY 4.0 (attribution Open-Meteo.com et CAMS affichée) ; voir la réserve sur l'usage commercial plus bas |
| **Risques naturels et technologiques** d'une adresse ou d'une commune française : chaque risque et son statut dans les mots de Géorisques, à l'adresse et dans la commune, lien vers le rapport officiel | `natural_risks` (famille `risks`) | « risques naturels au 20 avenue de Ségur 75007 Paris », « risque d'inondation à Marseille », « flood risk in Nice » | Géorisques (ministère de la Transition écologique, BRGM) ; geo.api.gouv.fr ; Base Adresse Nationale | Licence Ouverte 2.0 |
| **Étiquettes énergie (DPE)** d'une commune ou d'un code postal : répartition des diagnostics de A à G, part des passoires (F et G), consommation et émissions médianes, période couverte ; jamais un logement, rien sous 30 diagnostics | `energy_label` (famille `dpe`) | « répartition des étiquettes énergie dans le 75011 », « combien de passoires thermiques à Lille ? », « energy labels in Roubaix » | ADEME, « DPE Logements existants (depuis juillet 2021) » (data.ademe.fr, API data-fair) ; géocodeur de Bird pour une commune | Licence Ouverte 2.0 |
| **Médicament** : fiche officielle de référence d'un médicament nommé (forme, substances actives et dosages, titulaire, statut, prescription, présentations avec remboursement et prix, groupe générique, avis SMR / ASMR de la HAS dans ses mots, informations de sécurité, lien vers la fiche officielle) ; jamais un conseil | `find_medicine` (famille `medicine`) | « le Doliprane 1000 mg est-il remboursé ? », « fiche du médicament Spasfon », « is Clamoxyl 1 g prescription-only? » | Base de données publique des médicaments (ANSM, HAS, UNCAM), index local importé | Licence Ouverte (source et date de mise à jour affichées) |
| **Prix des carburants** près d'une commune, d'un code postal ou d'une adresse : les stations les moins chères pour un carburant (gazole, SP95-E10, SP95, SP98, E85, GPLc), le prix, le jour où il a été déclaré, l'adresse, la distance ; un prix ancien est dit, une station qui ne déclare plus n'est jamais « la moins chère » | `fuel_prices` (famille `fuel`) | « prix du gazole à Lyon », « station la moins chère près de Nantes pour du SP95 », « cheapest diesel near Lille » | « Prix des carburants en France, flux instantané v2 » (data.economie.gouv.fr, Opendatasoft Explore v2.1) ; géocodeur de Bird pour une commune ou une adresse | Licence Ouverte 2.0 |
| **Écoles, collèges, lycées** d'une commune ou d'un code postal : décompte par type (public, privé), puis nom, nature, adresse, téléphone et site quand l'annuaire les donne ; un annuaire, ni classement ni carte scolaire | `find_school` (famille `schools`) | « les collèges de Roubaix », « écoles maternelles à Annecy », « lycées publics à Brest », « high schools in Lille » | « Annuaire de l'éducation » (data.education.gouv.fr, `fr-en-annuaire-education`, Opendatasoft Explore v2.1) ; géocodeur de Bird pour une commune | Licence Ouverte 2.0 |

Chaque fiche : clair et sombre, 360 px et bureau, structure accessible (titres, `dl`, tableaux avec en-têtes, listes
ordonnées, textes alternatifs, contrastes du thème), ligne « Données : source · licence » avec les deux liens, et
**« Pour continuer »** : 2 ou 3 demandes suivantes construites à partir des champs de la fiche (mois suivant, les plus
citées, population depuis 1968, météo de la commune, restaurants près de l'adresse…), envoyées comme un message tapé ;
chacune déclenche la bonne fiche (vérifié). Le graphique d'une série reprend le module graphique de Bird (PNG, CSV,
.xlsx) avec la ligne de source, le jeu de données, la date de mise à jour et les ruptures de série signalées.

Code : `birds/harness/tools/opendata/` (clients), `birds/opendata_schemas.py` (schémas), `birds/web/static/opendata.js`
(fiches), `birds/web/opendata_widgets.py` (image signée et carte côté serveur).

## Deux sources accessibles en réponse texte

Pour « Quelle est la fréquentation de la gare de Lyon Part-Dieu ? », `station_traffic`
consulte [SNCF Gares & Connexions](https://ressources.data.sncf.com/explore/dataset/frequentation-gares/)
([ODbL](https://data.sncf.com/pages/licence)). Bird transmet le seul nom de la gare et examine au plus
12 résultats. Il demande une précision si le nom reste ambigu. Le total annuel compte les montées et
descentes, hors RATP. Les correspondances comptent deux fois depuis le changement de méthode de 2025.
La SNCF déconseille les comparaisons avec 2015–2024. Bird respecte la consigne `no-store` de la source
et espace les demandes de neuf secondes par processus pour un quota annoncé de 10 000 appels par jour.

Pour « Quel est le niveau de la nappe phréatique à Lille ? », `groundwater_level`
consulte [Hub’Eau, ADES et le BRGM](https://hubeau.eaufrance.fr/page/api-piezometrie).
Bird examine jusqu’à trois stations proches dans un rayon de 15 km du centre de la commune.
Il fournit la dernière mesure exploitable sur 30 jours de la station la plus proche qui en propose,
avec la date et le statut du relevé. La cote est en mètres NGF. La profondeur se mesure en mètres
par rapport au repère de la station, qui peut différer du sol.

## Le modèle décide

Dans le catalogue du routeur (`birds/harness/catalog.py`, famille `opendata`), le modèle choisit le module et
écrit ses arguments, validés (`catalog.check_args`, schéma imposé à vLLM) et **ancrés** dans les mots de
l'utilisateur (`birds/harness/opendata_route.py` : une année, un pays, une commune, un DOI absents de la demande sont
refusés ; « Germany » ancre « Allemagne »). Les analyseurs écrits à la main (`birds/harness/opendata_intents.py`)
sont des indices, le repli quand le routeur ne répond pas, et un veto contre les faux déclenchements connus :
rédaction (« rédige un article sur l'inflation »), mode d'emploi (« comment compter les jours ouvrés dans Excel ? »),
définition d'un nom commun (« c'est quoi un KPI ? »), données de l'utilisateur (« nos ventes depuis 2015 »,
« la population cible de notre campagne »), ou aucun mot de la famille. Le veto ne retire jamais ce que l'analyseur
de la famille lance lui-même.

Catalogue : 598 → 918 jetons (FR, tokenizer Qwen3.5), préfixe statique gardé en cache par vLLM.
Entraînement : `scripts/build_tools_mix.py`, famille `opendata` (390 demandes FR/EN gabaritées et 19 quasi-pièges ;
chaque étiquette valide, ancrée et non vetoée), soit 478 appels natifs et autant de décisions de routeur.
Évaluation : `scripts/router_data.py`, familles `opendata` (56 oui, 39 non) et `opendata_router` (9 demandes que les
analyseurs ne voient pas) ; un graphique de série officielle tracé par `get_statistics` compte comme le graphique
attendu de la famille `charts`.

## Règles de chaque client

- URL construites par le serveur à partir d'une base fixe, hôte dans une liste fermée (`http.HOSTS`), redirections
  interdites hors de l'hôte, `guard.fetch_bytes` (listes de refus, adresses privées, épinglage DNS, taille ≤ 2,5 Mo,
  délai ≤ 12 s).
- Espacement poli par hôte pour tout le processus (Insee Melodi : 2,1 s, quota anonyme ≈ 30 requêtes/min ;
  Nager.Date 0,5 s), au plus 6 requêtes amont par réponse, un nouvel essai après un 429 (1,2 s) ou une coupure, puis
  un message calme (« service occupé, réessayez dans une minute »), jamais un plantage.
- Cache selon la source : tables de jours fériés 30 jours, Wikipédia / Wikidata / Eurostat / Banque mondiale / Insee /
  OpenAlex / Crossref 1 jour, BOAMP 1 heure, communes et adresses 7 jours ; une réponse `no-store` n'est jamais gardée ;
  noms de fichiers du cache disque = empreintes.
- User-Agent générique qui nomme l'application et son site (étiquette Wikimedia, Crossref, OpenAlex), jamais une
  personne. Seule la demande elle-même part chez le fournisseur ; avec une pièce jointe, aucun appel automatique.
- Wikidata occupé : la fiche se construit avec le seul résumé Wikipédia ; une image n'est montrée que si Commons
  donne sa licence et son auteur, servie par `/api/img` (signée, même origine).
- Le texte des fournisseurs est une donnée externe (`guard.EXTERNAL_TOOLS`) : aucune instruction qu'il contient
  n'est suivie.

## Écartées, et pourquoi

| Source | Raison |
| --- | --- |
| Légifrance (API PISTE), Insee Sirene, France Travail, API Entreprise | clé ou compte obligatoire (PISTE / habilitation) |
| recherche-entreprises.api.gouv.fr, taux BCE | déjà intégrées (fiche entreprise, conversion de devises) |
| Hub'Eau hydrométrie (hauteurs des rivières), data.gouv.fr (catalogue) | sans clé et ouvertes : prochain lot (Hub'Eau eau potable : fait, voir plus bas) |
| Qualité de l'air : Atmo France, OpenAQ, LCSQA | l'API Atmo France et OpenAQ v3 demandent un compte ou une clé ; les fichiers LCSQA de data.gouv.fr (Licence Ouverte) sont des CSV quotidiens en masse : demande un index local. Open-Meteo est intégrée depuis le 09/12/2026 (`air_quality`), avec une réserve à lever avant tout usage commercial : voir « Qualité de l'air et pollens » plus bas |
| Google Scholar, Semantic Scholar sans clé | pas d'API ouverte (Scholar) ; quota anonyme partagé trop bas pour un service (Semantic Scholar) |
| DILA Légi / JORF en open data | archives en masse (XML), pas d'API de requête : demande un index local |

## Contrôle en direct des fournisseurs (28/11/2026)

`scripts/opendata_live.py` : un appel réel par fournisseur, avec le code des outils et le garde-fou réseau, depuis
l'environnement de développement (sortie partagée derrière un proxy).

| Fournisseur | Résultat | Durée |
| --- | --- | --- |
| calendrier.api.gouv.fr | ✓ mai 2027 : 4 fériés, 19 jours ouvrés | 0,6–0,8 s |
| Nager.Date | ✓ Allemagne 2027 : 19 fériés (dont régionaux) | 0,4 s |
| Wikipédia | ✓ résumé « Airbus », « Portugal » | 0,1–0,5 s |
| Wikidata, Commons | ✗ HTTP 429 à chaque essai (quota de la sortie partagée de l'environnement de développement, `Retry-After` ≈ 40 s) ; la fiche se replie sur le résumé Wikipédia | — |
| Eurostat | ✓ chômage France / Allemagne 2015-2025, 11 valeurs | 0,6 s |
| Banque mondiale | ✓ PIB France / Japon 2010-2025, 16 valeurs | 0,3–0,6 s |
| Insee Melodi | ✓ population de Roubaix, 18 recensements (1 coupure du proxy au 1er essai) | 1,3–1,4 s |
| BOAMP | ✓ 8 avis « maintenance informatique » (1 coupure du proxy au 1er essai) | 0,8–1,0 s |
| OpenAlex | ✓ 6 publications | 0,6–0,9 s |
| Crossref | ✓ DOI 10.1038/nature14539 « Deep learning » | 0,3–0,4 s |
| geo.api.gouv.fr | ✓ Roubaix 59512, 59100, 98 286 hab. (1 coupure du proxy au 1er essai) | 0,2 s |
| Base Adresse Nationale | ✓ 20 avenue de Ségur 75007 Paris | 0,7–1,2 s |

Le mode démo rejoue les vraies fonctions sur ces réponses enregistrées (`scripts/opendata_live.py --demo --record
birds/web/demo_data/opendata.json`, 60 ko, dates normalisées) ; la phrase de la démo est écrite à partir de la fiche
(`birds/web/opendata_demo.py`).

## Mesure du routeur en réel (28/11/2026, Bird S 4B, vLLM `structured_outputs`, `BIRD_ROUTER=hybrid`)

Jeu fixe : `scripts/router_eval.py --families … --per-class N --seed 0` (budget de la piste : 25 générations au plus).
« Avant » = le déploiement d'avant (aucun module de données ouvertes) ; pour les familles existantes, même appel avec
le catalogue sans la famille `opendata` (`--without-family opendata`).

| Jeu | n | avant (déploiement) | analyseurs seuls (hors ligne) | routeur réel, après |
| --- | --- | --- | --- | --- |
| `opendata` (3 oui, 3 non) | 6 | 0,500 (aucune fiche : 3 oui manqués) | 1,000 | **1,000** |
| `opendata_router` (3 oui que les analyseurs ne voient pas) | 3 | 0,000 | 0,000 | **1,000** |
| familles existantes `charts+`, `maps+`, `company_fx` (1 oui, 1 non chacune) | 6 | 1,000 (routeur réel, ancien catalogue) | 1,000 | **1,000** |

Latence d'un appel : p50 0,77 s (ouvertes), 0,70 s (existantes, 0,72 s avant) ; le premier appel après le réveil de
l'endpoint a dépassé le budget de 3 s et s'est replié sur les analyseurs (qui avaient raison). Aucun JSON invalide,
aucun veto. Constat en passant : avec l'ancien catalogue, le routeur proposait `get_weather` (Paris, demain) pour « la
population de Paris depuis 2012 » ; avec le nouveau, `get_statistics {population, Paris, 2012}`. Échantillon minuscule
(15 demandes) : il dit que l'intégration ne casse rien de visible, pas plus ; la mesure complète
(`--per-class 15`) reste à faire avec un budget plus large.

Tour complet dans l'application (même jour, `scripts/serve.py` sur l'endpoint réel, 1 280 px clair et 360 px sombre) :
« le chômage en France et en Allemagne depuis 2015 » → routeur `get_statistics` (+ `make_chart`, retiré par le harnais),
une étape `get_statistics` (0,4 s), courbe Eurostat avec source, jeu de données, licence et rupture de série, source
[1] Eurostat ; aucune requête vers un tiers, pas de défilement horizontal. Phrase du modèle : chiffres justes (10,4 → 7,7 %
et 4,4 → 3,8 %), mais « l'écart s'élargit » est faux (6,0 → 3,9 points) : le commentaire de tendance n'est pas
vérifié par le harnais (voir « Non vérifié »).

## Correctifs d'audit (28/11/2026) : données de l'utilisateur, J+N, tâches sur un texte, unités

Faux déclenchements relevés par l'audit, corrigés dans l'analyseur **et** dans `veto_reason` (le veto s'applique même
quand un analyseur se déclenche) : chiffres de l'utilisateur (« inflation de mes loyers », « le chômage dans mon
équipe », « exportations de notre PME », « inflation des salaires »), aucun pays rempli quand l'utilisateur n'en nomme
pas (ancrage), congés / contrat / projet de l'utilisateur, « J+30 » nu (jours calendaires : plus de carte en jours
ouvrés, et l'ancrage refuse un `add_days` sans « ouvrés / working days »), tâches sur un texte (translate, summarize,
proofread, rewrite, corrige, mets en forme), appels d'offres de l'utilisateur (« que nous avons perdus ») et requête
BOAMP qui commence par une relative. Fiche entité : moins de 10 → deux chiffres significatifs (« 0,44 km² », plus
« 0 km² ») ; une somme sans devise connue n'est plus affichée (SEK ajoutée).

Mesure avant / après sur le jeu fixe (`scripts/trigger_bench.py`, 22 nouveaux « non » + 1 nouveau « oui » dans
`bench_opendata.py`, repris par `router_data.py` pour l'évaluation du routeur) :

| Jeu | avant (c4635bb) | après |
| --- | --- | --- |
| famille `opendata` (118) | 99/118 (19 faux déclenchements sur 61 « non ») | **118/118** |
| 22 nouveaux « non », fusion hybride si le modèle ne choisit rien | 14 cartes rajoutées par `router.merge` | **0** |
| banc complet | 1 954/1 973 | **1 973/1 973** |

Douze exemples négatifs d'entraînement ajoutés (`build_tools_mix.py`, `odn8`–`odn12`, `odne3`), formulés autrement
que le banc. E2E `scripts/opendata_ui_smoke.js` : 5 demandes « non » ajoutées (aucune fiche, 360 / 1 280 px, clair / sombre),
17 cas × 4 mises en page, toutes les vérifications passent. Mesure du routeur en réel non refaite : l'endpoint était en pause (« ask a maintainer to restart it »).

## Eau du robinet (02/12/2026) : `water_quality`, Hub'Eau

« L'eau du robinet est-elle potable à Lille ? » : la commune est trouvée sur geo.api.gouv.fr (code Insee), puis **une**
requête Hub'Eau (`/api/v1/qualite_eau_potable/resultats_dis`, 12 derniers mois, plus récents d'abord, champs utiles
seulement) donne les résultats de ses réseaux. La fiche : le **verdict officiel** du dernier prélèvement (drapeaux de
conformité de l'ARS aux limites et aux références de qualité, dit en mots avec une icône : conforme, conforme aux limites
avec une référence dépassée, non conforme), la **conclusion de l'ARS mot pour mot**, les 5 résultats les plus demandés
(E. coli, entérocoques, nitrates, pesticides, dureté) avec leur limite et une jauge quand la limite est « ≤ N » dans la
même unité, les autres derrière « + n autres résultats », les 12 mois (nombre de prélèvements conformes et non conformes,
une barre par prélèvement, plus haute et rouge quand il est non conforme), le réseau, l'exploitant, le maître d'ouvrage,
les autres réseaux de la commune, « Copier le résultat », 2 demandes suivantes (fiche commune, météo) et la ligne
« Données : Hub'Eau · contrôle sanitaire (ministère de la Santé, ARS) · Licence Ouverte 2.0 ». Bird ne juge rien : aucun
avis médical, aucun seuil recalculé ; la jauge n'est qu'une part de la limite publiée.

Le modèle décide (entrée de catalogue `water_quality`, famille `water`, commune ancrée dans les mots de l'utilisateur) ;
l'analyseur `birds/harness/water_intents.py` n'est qu'un indice et un repli, et son veto écarte les quasi-pièges connus :
eau de mer, baignade, piscine, bouteille, facture ou prix, puits ou filtre de l'utilisateur, fontaine à trouver (la
carte), qualité de l'air, fuite ou dégât des eaux, rédaction ou leçon sur l'eau, ville étrangère. Mesures avant / après :
`docs/measures/water-2026-12-02.md` (banc 5 074/5 074 → 5 914/5 914, familles `water` 53/53 et `water_cross` 787/787).

Non vérifié en direct : Hub'Eau était injoignable depuis l'environnement de développement (proxy de sortie). Tests sur un
échantillon au schéma publié, marqué comme tel (`tests/fixtures/hubeau_qualite_eau_sample.json`) ; la démo n'affiche la
fiche qu'après un enregistrement réel (`scripts/opendata_live.py --demo --record birds/web/demo_data/water.json`).

## Vos droits et démarches (04/12/2026) : `find_demarche`, Service-Public.gouv.fr

« Congé paternité salarié », « comment refaire ma carte d'identité ? », « je suis né à l'étranger, comment avoir mon
casier judiciaire ? » : Bird affiche la **fiche officielle** de Service-Public.gouv.fr. Les jeux XML de la DILA
(Particuliers et Entreprendre, `https://lecomarquage.service-public.fr/vdd/3.4/{part,pro}/zip/vosdroits-latest.zip`,
Licence Ouverte 2.0) sont importés **chaque semaine côté serveur** par `scripts/demarches_import.py` (garde d'egress :
un seul hôte autorisé, adresses publiques, taille et durée plafonnées ; un import trop court garde l'index précédent)
dans un index compact (`birds/harness/demarches_index.py` : un zip, `meta.json` en mémoire pour la recherche BM25, une
fiche JSON lue à la demande). Ordre de lecture : `BIRD_DEMARCHES_INDEX`, puis `$BIRD_HOME/demarches/index.zip` (Bird
local : aucune requête au moment de la question), puis `birds/data/demarches/index.zip` (déploiement, ignoré par git).
Code de sortie de l'import : 0, 2 (trop court, index précédent gardé), 3 (construit sans l'un des deux publics, dit dans
le rapport `failed`), 1 (aucun téléchargement). Mode sécurisé : l'outil ne fait aucune requête, mais **aucun filtrage
d'outils propre au mode sécurisé n'existe dans le code** ; « fonctionne hors ligne en mode sécurisé » est une propriété
de l'outil (index local), pas une vérification du mode.
**Sans import, le module n'est pas proposé** (catalogue et outils) : aucune règle n'est écrite à la main.

Le modèle décide deux fois : l'entrée de catalogue `find_demarche` (famille `demarches`, besoin dans les mots de la
personne, situation si elle la dit), puis le choix `{fiche_id, situation}` parmi les 6 meilleures fiches, par un appel
structuré dont les valeurs ne peuvent être que celles des candidates (repli BM25 avec seuil). Le harnais construit
ensuite la fiche à partir du XML seul : situations en onglets (celle de la personne ouverte), sections numérotées, cas,
boutons CERFA (`ServiceEnLigne type="Formulaire"`), services en ligne, organisme compétent, délais écrits dans la fiche
(cités tels quels ; une date n'est calculée que si la fiche dit que le délai court à partir d'un acte de la personne,
« à partir de la date de la signature », « de la réception de la décision » ; jamais pour un délai avant un événement,
une période passée ou un « nouveau délai » ; en jours ouvrés dans ce cas, une suite propose `work_calendar`), et
« Mis à jour le … · Source : Service-Public.gouv.fr (DILA) · Licence Ouverte 2.0 ». 2-3 suites concrètes (autre
situation, question de la fiche, formulaire ; en anglais, des suites en anglais). Appel natif du modèle comme appel
prérempli : le même choix structuré ; sans modèle, le repli BM25 exige un score de 4 et une fiche qui nomme plus de la
moitié de la demande (pondérée idf), sinon « aucune fiche ». L'analyseur `birds/harness/demarches_intents.py` n'est qu'un indice ; son
veto écarte les quasi-pièges : rédiger sur une démarche, code (clé RSA, formulaire HTML), avis ou débat, chiffres (le
taux de chômage est la fiche statistiques), autre pays, carte géographique, « déclaration des droits de l'homme »,
« acte II », un document de la personne (« le préavis du contrat.txt »), sans bloquer « le document à fournir », un
frontalier qui demande pour la France ni « la carte du combattant ». Entraînement : `scripts/build_tools_mix.py`
(famille `demarches`) et `birds/synth/tools_v2.py` (`g_demarche`, `fu_demarche`). Mesures :
`docs/measures/demarches-2026-12-04.md` (banc 14 691/14 691 → 15 982/15 982 → 15 985/15 985 après revue).

Non vérifié en direct : les hôtes de la DILA étaient injoignables depuis l'environnement de développement. Tests sur 31
fiches réelles d'une copie de février 2024 (`tests/fixtures/demarches/`, jamais lues en production).

## Fiche officielle de Bird (02/12/2026) : `about_bird`, dossier de presse

« Qui est Arthur Dubrou ? », « qui t'a créé ? », « c'est quoi Bird AI ? », « contact presse de Bird » : la fiche vient
d'une seule source versionnée, `birds/harness/tools/opendata/about.py`, copiée du dossier de presse et de la page presse
(aucun chiffre nouveau, jamais le matériel, le modèle de base ni le lieu d'exécution ; `tests/test_about.py` vérifie les
deux). Données locales : même fiche en ligne, en Bird local et en démo. C'est la fiche « entité » marquée `first_party`
(« Fiche officielle », source « Bird Models · dossier de presse », texte officiel, date). Le modèle choisit `about_bird`
(catalogue, famille `about`) ; `lookup_entity` sert la même fiche, avant Wikipédia, pour un nom qui est celui de Bird
(nom entier seulement). L'analyseur `birds/harness/about_intents.py` est un indice et un garde-fou : jamais pour un autre
Arthur, un autre fondateur, un autre « Bird », ni pour un mail ou une présentation à rédiger. Après un `lookup_entity`
sans fiche, la recherche web revient dans le bloc d'outils quand elle est configurée ; sinon Bird le dit calmement
(« la recherche web n'est pas disponible pour le moment »). Mesures : `docs/measures/about-bird-2026-12-02.md`.

## L'heure verte (04/12/2026) : `energy_now`, RTE éCO2mix

**Rapprocher les besoins de l'énergie disponible**, au quotidien : « l'électricité est-elle verte en ce moment ? »,
« quand lancer ma machine / mon calcul ce soir ? ». **Une** requête ODRÉ (export JSON du jeu `eco2mix-national-tr` :
8 derniers jours, champs utiles seulement, fuseau Europe/Paris), en cache partagé 15 minutes (type de cache `energy`),
hôte `odre.opendatasoft.com` ajouté à la liste blanche du garde de sortie ; le navigateur ne contacte personne.

La fiche « Énergie maintenant » : l'intensité carbone du dernier point publié (g CO₂/kWh) avec l'heure et le délai de
publication ; un **verdict en mots et en icône** (parmi les heures les plus décarbonées de la semaine, dans la moyenne,
plus carboné que d'habitude : rang parmi les heures des 7 derniers jours) ; la fourchette de la semaine et la part bas
carbone ; le **créneau plus vert** de 2 h dans la fenêtre demandée (24 h, ce soir et cette nuit, d'ici ce soir, demain),
marqué « estimé » et retenu seulement s'il est au moins 10 % sous la mesure actuelle ; la courbe des 24 h mesurées
(trait plein) puis estimées (tirets), le créneau en bande, une bulle par heure et le tableau heure par heure ; le mix
par source en barre segmentée avec légende, consommation et échanges ; « Copier » ; 2 demandes suivantes (une autre
fenêtre) et le brief ; la ligne « Données : RTE éCO2mix · ODRÉ · Licence Ouverte v2.0 (Etalab) ».

Honnêteté : l'estimation est la **médiane de la même heure sur les 7 derniers jours** (une habitude du réseau, jamais
une prévision de RTE, dit sur la fiche et au modèle) ; c'est le mix du **réseau national** (France métropolitaine),
**pas l'électricité de Bird** (dit sur la fiche, dans le brief et dans l'instruction au modèle, qui ne doit ni ajouter
de chiffre ni culpabiliser). Aucune programmation de tâche ici (lot 2).

Brief du matin : section « L'énergie aujourd'hui » après les marchés (intensité à l'heure du brief, verdict, créneau
plus vert estimé du jour, petite courbe, source), seulement pour une ville de France métropolitaine ; ailleurs (pays
étranger, DROM, Corse : autre réseau) aucune section ; si éCO2mix ne répond pas, une ligne calme.

Le modèle décide (entrée de catalogue `energy_now`, famille `energy`, argument `when` obligatoire) ; l'analyseur
`birds/harness/energy_intents.py` n'est qu'un indice et un repli, et son veto écarte les quasi-pièges connus : le vert
couleur, l'énergie au sens figuré, la consommation de Bird ou d'une IA (panneau Empreinte), prix, tarifs et heures
creuses, compteur de l'utilisateur, coupures, panneaux solaires, historique, rédaction ou leçon, pays étranger. Mesures :
`docs/measures/energy-2026-12-04.md` (banc 14 691/14 691 → 16 312/16 312, `energy` 78/78, `energy_cross` 1 235/1 235).

Calcul (relecture du 04/12) : toute l'arithmétique du temps se fait en UTC, Paris seulement à l'affichage (délai juste
au changement d'heure, deux heures de 2 h à l'automne, aucune heure inexistante au printemps) ; un créneau peut finir
pile à la fin de la fenêtre (6-8 h pour la nuit, 22-24 h pour demain) ; « ce soir » demandé à l'aube vise la soirée ;
une fenêtre de moins de 2 h (« aujourd'hui » après 22 h) cherche sur les 24 h à venir et le dit ; « maintenant est déjà
un bon moment » seulement si le verdict est vert ou dans la moyenne ; le verdict ne nomme aucune cause non calculée ;
nombres non finis ou démesurés ignorés ; la courbe place chaque point à son heure (une heure manquante reste un trou)
et le point « maintenant » est la mesure affichée ; le brief fait une seule requête et une section ne peut jamais le
casser ; une ville au pays inconnu n'a pas la section française.

Non vérifié en direct : ODRÉ était injoignable depuis l'environnement de développement (proxy de sortie). Tests sur un
échantillon au schéma publié, marqué comme tel (`tests/fixtures/eco2mix_national_tr_sample.json`) ; la démo n'affiche
la fiche qu'après un enregistrement réel (`scripts/opendata_live.py`).

## Qualité de l'air et pollens (09/12/2026) : `air_quality`, Open-Meteo (CAMS)

« Qualité de l'air à Lille », « pollens à Nantes cette semaine », « air quality in Berlin today » : le lieu est trouvé
avec le géocodeur de Bird (celui de la météo), puis **une** requête à l'API Air Quality d'Open-Meteo
(`https://air-quality-api.open-meteo.com/v1/air-quality`, coordonnées arrondies à deux décimales, `timezone=auto`,
`forecast_days=4`) donne l'heure courante et quatre jours horaires. La fiche : l'**indice européen de qualité de l'air**
(`european_aqi`) et sa **classe dite en mots** avec une icône (Bon, Moyen, Dégradé, Mauvais, Très mauvais, Extrêmement
mauvais), l'échelle des six classes où la classe courante est nommée, le polluant dominant (le plus fort des
sous-indices `european_aqi_pm2_5`, `_pm10`, `_nitrogen_dioxide`, `_ozone`), les quatre polluants en µg/m³ avec leur
classe, les 24 prochaines heures (barres et une phrase : mini, maxi, heure du pic), une ligne par jour (mini, maxi,
classe du maxi, pollen principal), les six pollens (aulne, bouleau, graminées, armoise, olivier, ambroisie, en
grains/m³) quand il y en a, « Copier le résultat », 2 demandes suivantes (météo ; risques naturels en France, carte
ailleurs) et la ligne « Données : Open-Meteo.com · CAMS (Copernicus Atmosphere Monitoring Service) · CC BY 4.0 ».
Hors d'Europe l'API renvoie `null` pour les pollens : la fiche le dit (« disponibles en Europe seulement ») ; hors
saison elle renvoie 0 : la fiche dit « aucun pollen modélisé ». Bird n'ajoute aucun seuil : un pollen a une
concentration, jamais un « niveau de risque » ; la note dit « Repère, pas un avis médical : prévision modélisée (CAMS),
pas une mesure de station ». Cache : 1 heure (famille `air`). Erreurs comme les autres clients : un nouvel essai après
un 429 ou un 5xx, aucun après un délai dépassé, puis le message calme « source indisponible » ; jamais de fiche vide.

Le modèle décide (entrée de catalogue `air_quality`, famille `air`, lieu ancré dans les mots de l'utilisateur) ;
l'analyseur `birds/harness/air_intents.py` n'est qu'un indice et un repli, et son veto écarte les quasi-pièges connus :
air intérieur, purificateur, capteur, climatisation, Air France, MacBook Air, autres pollutions (eau, sols, bruit),
pollen d'abeille, traitements et symptômes (jamais d'avis médical), classements, historiques et statistiques,
vignette Crit'Air, rédaction, code, leçon ou définition sans lieu. « qualité de l'air à Lyon » et « air quality in
Paris today », jusque-là des « non » de la famille `water`, sont maintenant des « oui » de la famille `air` (et
restent des « non » pour la fiche de l'eau).

**Réserve de licence, à lever avant un usage commercial.** Les données sont sous CC BY 4.0, mais l'API gratuite
d'Open-Meteo est réservée par ses conditions à l'usage non commercial (c'est la raison pour laquelle cette source
figurait jusqu'ici dans « Écartées ») ; un service commercial doit prendre l'abonnement API d'Open-Meteo (hôte et clé
dédiés) ou héberger lui-même le moteur open source. L'intégration a été demandée telle quelle ; l'hôte est une seule
ligne de `http.HOSTS` et la base une constante de `air.py`. Les pages de documentation et de licence d'open-meteo.com
étaient injoignables depuis l'environnement de développement : le texte d'attribution, les conditions d'usage et la
table des classes de l'indice (0-20 bon, 20-40 moyen, 40-60 dégradé, 60-80 mauvais, 80-100 très mauvais, au-delà
extrêmement mauvais, borne haute exclue) sont repris de mémoire et **restent à relire sur le site**.

Vérifié en direct le 09/12/2026 : l'API elle-même (Lille, New York, Delhi, et Lyon en mai 2026 par `start_date` /
`end_date`), enregistrée dans `tests/fixtures/openmeteo_air_*.json` : champs et unités, `current.time` à l'heure locale
(« 21:30 » à Delhi), pollens `null` hors d'Europe et à 0 hors saison, HTTP 400 `{"error": true, "reason": …}` sur une
coordonnée fausse, en-têtes de quota (600 appels/min). Le chemin réel `http.get` → garde d'egress a répondu pour cet
hôte, résolution DNS simulée (le bac à sable n'a pas de DNS local). La démo rejoue l'enregistrement de Lille
(`birds/web/demo_data/air.json`) et dit « pas dans l'enregistrement » pour tout autre lieu. Non vérifié : le géocodeur
en direct (injoignable ici ; réponses enregistrées), une fiche avec pollens en saison à l'écran (testée sur la fenêtre
de mai 2026, non capturée), et le routeur avec le vrai modèle (aucune mesure réelle ni fine-tuning ici : seuls les
analyseurs, le veto et l'ancrage sont mesurés, banc `air` 57/57, `air_veto` 60/60, `air_cross` 1 604/1 604).

## Risques naturels et technologiques (09/12/2026) : `natural_risks`, Géorisques

« Risques naturels au 20 avenue de Ségur 75007 Paris », « risque d'inondation à Marseille », « flood risk in Nice » :
**une** requête Géorisques, le rapport « Connaître les risques près de chez moi »
(`https://georisques.gouv.fr/api/v1/resultats_rapport_risque`, un seul paramètre parmi `code_insee`, `latlon` et
`adresse`). Pour une commune, Bird la trouve sur geo.api.gouv.fr et envoie son `code_insee` ; pour une adresse, il la
géocode sur la Base Adresse Nationale (le géocodeur d'adresses de `find_commune` ; un score inférieur à 0,5 n'affiche
rien plutôt qu'une autre adresse) et envoie `latlon=lon,lat`. La réponse liste 12 risques naturels (inondation,
remontée de nappe, risques côtiers, séisme, mouvements de terrain, recul du trait de côte, retrait-gonflement des
argiles, avalanche, feu de forêt, volcan, vent violent, radon) et 6 technologiques (ICPE, nucléaire, canalisations de
matières dangereuses, pollution des sols, rupture de barrage, risques miniers), chacun avec `present` et deux statuts
dans les mots de Géorisques, à l'adresse et dans la commune (« Risque Existant - faible | modéré | important »,
« Risque Concerne », « Risque non Concerne », « Risque non Connu », « Risque Inconnu »).

La fiche : le lieu, la commune et la date de consultation, un résumé (« 4 risques identifiés à cette adresse · 9
recensés dans la commune »), chaque risque présent avec son **statut en mots** (une icône et trois petites marches
pour le niveau doublent le mot, jamais la couleur seule), le statut de la commune à côté pour une adresse, les risques
non signalés derrière un repli, le bouton « Rapport complet sur Géorisques » (l'adresse du rapport officiel que
Géorisques renvoie pour ce lieu même ; tout autre hôte est remplacé par la page d'accueil du service), « Copier le
résultat », 2 demandes suivantes et la ligne « Données : Géorisques (ministère de la Transition écologique, BRGM) ·
Licence Ouverte 2.0 ». La note dit : « Information reprise de Géorisques : ce n'est pas l'état des risques
réglementaire (vente, location). « Non connu » ou « inconnu » ne veut pas dire « sans risque ». » Bird ne calcule
aucun niveau ni score ; un libellé de statut inconnu du code est affiché tel que Géorisques l'a écrit. En anglais, les
18 risques du rapport ont un nom anglais ; le rapport officiel reste en français, et la fiche le dit.

Le modèle décide (entrée de catalogue `natural_risks`, famille `risks`, adresse ou commune ancrée dans les mots de
l'utilisateur) ; l'analyseur `birds/harness/risks_intents.py` n'est qu'un indice et un repli, et son veto écarte les
quasi-pièges connus : les autres « risques » (crédit, projet, psychosociaux, santé, cyber, bourse), l'actualité et les
alertes en cours (« séisme au Japon hier », « vigilance crues aujourd'hui » : un registre d'exposition connue, jamais
ce qui se passe maintenant), assurance et indemnisation, prix et travaux, un autre pays, rédaction, leçon ou
définition sans lieu.

Vérifié en direct le 09/12/2026 : l'API (quatre adresses par `latlon` : Paris 7e, Marseille, Chamonix, Pointe-à-Pitre ;
Roubaix par `code_insee` ; le 404 `{"message": "Les paramètres saisis ne sont pas correct."}` d'un point hors de
France), enregistrée dans `tests/fixtures/georisques_rapport_*.json` ; le schéma OpenAPI (`/api/v3/api-docs`) ;
l'en-tête `Cache-Control: no-store` (donc **aucune réponse gardée**, la famille de cache `risks` ne sert qu'à la
console). Le chemin réel `http.get` → garde d'egress a répondu pour cet hôte, résolution DNS simulée.
**Défaut connu de la source** : Géorisques ferme environ une connexion sur trois sans répondre, par rafales ; le client
fait deux tours de deux essais (0,4 s entre les deux), puis rend le message calme « source indisponible ». Un 404 est
« pas de rapport pour ce lieu », jamais une erreur. La démo rejoue Roubaix et le 20 avenue de Ségur
(`birds/web/demo_data/risks.json`). Non vérifié : geo.api.gouv.fr et la Base Adresse Nationale en direct
(injoignables ici ; réponses enregistrées de la démo), le paramètre `adresse` de Géorisques (non utilisé), les
conditions de réutilisation relues sur le site (Licence Ouverte 2.0 reprise de la documentation publique), et le
routeur avec le vrai modèle (aucune mesure réelle ni fine-tuning ici ; banc `risks` 56/56, `risks_veto` 59/59,
`risks_cross` 1 605/1 605).

Mesure avant / après des deux outils (09/12/2026, `scripts/trigger_bench.py`) : 20 724/20 724 → 24 165/24 165, toutes
les lignes à 0 manqué et 0 faux. Tests : `tests/test_air.py`, `tests/test_risks.py`, `tests/js/air.test.mjs`,
`tests/js/risks.test.mjs`. Captures regardées (démo, 360 px sombre et 1 280 px clair, français et anglais) : pas de
défilement horizontal, aucun tiers contacté, aucune erreur CSP.

## Étiquettes énergie des logements (09/12/2026) : `energy_label`, ADEME

« Répartition des étiquettes énergie dans le 75011 », « combien de passoires thermiques à Lille ? », « energy labels in
Roubaix » : la répartition des diagnostics de performance énergétique (DPE) d'une **commune** ou d'un **code postal**
sur les étiquettes A à G. Source : le jeu « DPE Logements existants (depuis juillet 2021) » de l'ADEME
(`https://data.ademe.fr/datasets/dpe03existant`, identifiant `meg-83tjwtg8dyz4vv7h1dqe`, 16 140 637 lignes, mis à jour
le 02/12/2026, **Licence Ouverte 2.0**), lu par son API data-fair
(`https://data.ademe.fr/data-fair/api/v1/datasets/dpe03existant/`), sans clé. Faits établis par appels réels le
09/12/2026 : `values_agg?field=etiquette_dpe&size=0&agg_size=10&code_insee_ban_eq=59512` rend le nombre de diagnostics
par étiquette ; `simple_metrics_agg?fields=conso_5_usages_par_m2_ep,emission_ges_5_usages_par_m2,date_etablissement_dpe`
`&metrics=min,max,percentiles` rend les médianes (approchées : elles varient d'un appel à l'autre, d'où des entiers) et
la période ; filtres `code_insee_ban_eq`, `code_insee_ban_in`, `code_postal_ban_eq` ; un code inconnu rend
`{"total":0,"aggs":[]}` ; `Cache-Control: max-age=300` ; limites anonymes de la documentation de l'API : 600 requêtes
par minute et 20 s de calcul cumulé par minute, 429 au-delà. Les autres jeux (logements neufs, tertiaire, DPE d'avant
juillet 2021) ne sont pas lus.

**Vie privée : des agrégats seulement.** Le jeu contient des adresses ; Bird ne lit jamais une ligne (`/lines`), ne
filtre jamais sur une adresse et n'envoie que deux requêtes d'agrégat (trois pour un code postal : les noms de ses
communes viennent de l'agrégat `nom_commune_ban`, sans géocodeur). Une adresse ou un numéro de DPE dans la demande est
refusé avant toute requête (outil, analyseur et veto). **Seuil : sous 30 diagnostics** (`MIN_TOTAL`), la fiche n'affiche
ni répartition, ni médiane, ni même le nombre, et les médianes ne sont pas demandées. Paris, Lyon et Marseille sont
interrogées par leurs arrondissements (le code 75056 seul ne contient que 419 lignes, les codes 75101 à 75120 en
contiennent 874 032).

La fiche : le lieu (et les communes d'un code postal), le nombre de diagnostics et la période, quatre repères
(étiquette la plus fréquente, part et nombre de passoires F et G, consommation médiane en kWh/m²/an d'énergie primaire,
émissions médianes en kg CO₂/m²/an), une barre par étiquette avec **sa lettre, sa part et son nombre en texte** (les
sept couleurs officielles de l'étiquette ne font qu'appuyer ; phrase complète pour les lecteurs d'écran), la réserve
(« Seuls les logements diagnostiqués depuis juillet 2021 sont comptés : ce n'est pas tout le parc, et un logement
diagnostiqué deux fois compte deux fois. Bird n'affiche jamais le DPE d'une adresse. »), « Copier le résultat », 2
demandes suivantes, source et licence en lien. Il n'existe pas de « DPE moyen » : la fiche et le texte de l'outil
donnent l'étiquette la plus fréquente et des médianes.

Le modèle décide (`energy_label` au catalogue, famille `dpe`, argument `place` ancré dans les mots de la personne) ;
`birds/harness/dpe_intents.py` préremplit les demandes claires et nomme les quasi-pièges : un logement précis (adresse,
« mon DPE », numéro de DPE), le diagnostic comme prestation (prix, diagnostiqueur, validité), la loi et les travaux,
l'étiquette d'un appareil, les définitions, la rédaction, un autre pays, et les fichiers à analyser (« analyse ce CSV
de DPE » revient aux outils d'analyse ou à Bird Runner, jamais à cette fiche). Banc : `dpe` 49/49, `dpe_veto` 52/52,
`dpe_cross` 1 703/1 703.

Vérifié : l'API en direct le 09/12/2026 (réponses réelles dans `tests/fixtures/ademe_dpe_*.json` : Roubaix, Lille,
Paris par arrondissements, 75011, 48000, une commune de 3 diagnostics, une de 33, un code inconnu), la démo
(`birds/web/demo_data/dpe.json` : Roubaix et 75011). **Non vérifié** : geo.api.gouv.fr en direct (injoignable ici : la
commune est trouvée avec la réponse enregistrée de Roubaix ; le chemin par code postal ne l'utilise pas), l'outil en
direct à travers le garde d'egress de Bird (le proxy de la session refuse les connexions épinglées par IP ; les
mêmes URL ont été appelées avec curl), et le routeur avec le vrai modèle (aucune mesure réelle ni fine-tuning ici).

## Médicaments : fiche officielle de référence (09/12/2026) : `find_medicine`, base de données publique des médicaments

« Le Doliprane 1000 mg est-il remboursé ? », « fiche du médicament Spasfon », « is Clamoxyl 1 g prescription-only? » :
la fiche de référence d'un médicament **nommé**, lue dans la base de données publique des médicaments
(`https://base-donnees-publique.medicaments.gouv.fr/`, ANSM, HAS, UNCAM). Faits établis le 09/12/2026 : le site n'a pas
d'API (`/api` répond 404) ; `robots.txt` autorise tout ; la page `/telechargement` publie onze fichiers texte tabulés
sans en-tête (`CIS_bdpm.txt` 12 colonnes et 15 884 spécialités, `CIS_CIP_bdpm.txt` présentations, prix et taux,
`CIS_COMPO_bdpm.txt` compositions, `CIS_CPD_bdpm.txt` conditions de prescription, `CIS_GENER_bdpm.txt` groupes
génériques, `CIS_HAS_SMR_bdpm.txt` et `CIS_HAS_ASMR_bdpm.txt` avis, `HAS_LiensPageCT_bdpm.txt` liens des avis,
`CIS_InfoImportantes.txt` informations de sécurité, `CIS_CIP_Dispo_Spec.txt` ruptures et tensions, `CIS_MITM.txt`),
aux **encodages mélangés** (UTF-8 pour certains, Windows-1252 pour d'autres) ; la base est mise à jour chaque mois (la
page dit « Dernière mise à jour le 30/11/2026 ») ; chaque spécialité a sa page `/medicament/<CIS>/extrait`.

**Licence.** « Licence Ouverte », avec les conditions écrites sur la page de téléchargement : ne pas altérer les
données ni en dénaturer le sens, mentionner la source **et sa date de mise à jour**, ne pas laisser croire que l'ANSM,
la HAS ou l'UNCAM cautionnent la réutilisation, tenir les données à jour. Ce que Bird en fait : la source et la licence
sont en lien sur chaque fiche avec « base mise à jour le … · importée le … » ; les libellés (forme, statut, conditions
de prescription, avis de la HAS) sont affichés **dans les mots de la source**, en français quelle que soit la langue de
l'interface (`lang="fr"`), jamais réécrits ; un avis trop long est coupé par « … » et renvoie à l'avis complet ; un
import de plus de 45 jours est signalé sur la fiche (« Import ancien : vérifiez sur la fiche officielle »).

**Index local, jamais de téléchargement à la demande** (comme « Vos droits et démarches ») :
`scripts/medicines_import.py` télécharge les fichiers par le garde d'egress (seul hôte permis : celui de la base),
lit la date de mise à jour sur la page, construit `index.zip` (15 884 spécialités, 14,7 Mo, 3,5 s) et l'écrit de façon
atomique dans `$BIRD_HOME/medicines/` ou `BIRD_MEDICINES_INDEX` ; **l'index précédent est gardé** si un fichier
essentiel manque, si le téléchargement est tronqué (moins de 5 000 spécialités) ou si la date de mise à jour est
introuvable. À lancer une fois par mois (après la mise à jour de la base). Le module **n'est proposé au modèle que si
l'index existe** (`router.available_names`, `Agent._allowed`). La recherche est exacte (mots du nom ou d'une substance,
code CIS ou CIP) : aucun rapprochement approximatif, un nom voisin n'est pas le médicament.

**Ce n'est jamais un avis médical.** La fiche porte toujours la note « Information officielle de référence, pas un avis
médical. Bird ne donne ni posologie ni conseil de prise. Pour tout usage, demandez à votre médecin ou à votre
pharmacien. » ; le texte de l'outil impose au modèle de ne reprendre que la fiche, sans posologie, conseil de prise,
association, interaction ni affirmation médicale ajoutée, et de finir par la même phrase. Un nom qui correspond à
plusieurs spécialités (dosages, formes) affiche une **liste** : la personne choisit, Bird ne choisit jamais un dosage
à sa place. **Veto** (`birds/harness/medicine_intents.py`) : une demande de conseil sans médicament nommé (« que
prendre contre le mal de tête ? », « quelle dose pour un enfant de 20 kg ? », « quel médicament contre la toux ? »)
n'obtient aucune fiche, quoi que propose le modèle ; une demande de conseil qui nomme un médicament (« puis-je prendre
du Doliprane avec de l'alcool ? ») n'est jamais préremplie par l'analyseur : le modèle peut afficher la fiche de
référence du médicament nommé, dont le texte interdit le conseil. Le nom doit être dans les mots de la personne, dosage
compris (un dosage inventé par le modèle est refusé) ; un nom lu dans un fichier joint (une ordonnance) n'est jamais
cherché. Les réponses ne sont ni mises en cache de réponses ni comptées dans les statistiques de demandes répétées.
Banc : `medicine` 49/49, `medicine_veto` 53/53, `medicine_cross` 1 704/1 704.

Vérifié : les onze fichiers réels du 09/12/2026 (import complet depuis les fichiers téléchargés avec curl ; 53
spécialités réelles gardées dans `tests/fixtures/bdpm/`, octets et encodages intacts ; l'index de la démo et des tests,
`birds/web/demo_data/medicines.zip`, en est construit). **Non vérifié** : le téléchargement par `medicines_import.py`
à travers le garde d'egress (le proxy de la session refuse les connexions épinglées par IP ; le chemin d'échec a été
vu : index précédent gardé, code de sortie 2), la stabilité des noms de fichiers dans le temps, et le routeur avec le
vrai modèle (aucune mesure réelle ni fine-tuning ici). Défauts connus : pas de recherche approximative (une faute de
frappe ne trouve rien, la fiche le dit et demande le nom exact de la boîte) ; un taux de remboursement vide dans la
base est affiché « non indiqué dans la base », sans l'interpréter ; la base ne couvre que les médicaments à usage humain
autorisés en France.

Mesure avant / après des deux outils (09/12/2026, `scripts/trigger_bench.py`) : 25 642/25 642 → 29 297/29 297, toutes les lignes à
0 manqué et 0 faux, dont `native_not_file_job` 45/45 (les demandes de ces deux outils natifs ne lancent jamais une
tâche de fichier de Bird Runner). Tests : `tests/test_dpe.py`, `tests/test_medicine.py`, `tests/js/dpe.test.mjs`,
`tests/js/medicine.test.mjs`. Captures regardées (démo, 360 px sombre et 1 280 px clair, français et anglais) : pas de
défilement horizontal, aucun tiers contacté, aucune erreur CSP.

## Prix des carburants et annuaire des écoles (09/12/2026) : `fuel_prices`, `find_school`

Deux outils sans clé, sur le modèle de `energy_label` : un outil (`birds/harness/tools/opendata/fuel.py`,
`schools.py`), une fiche (`static/fuel.js` / `.css`, `static/schools.js` / `.css`, chargées avec la fiche), une entrée
de catalogue, des indices et un veto (`birds/harness/fuel_intents.py`, `school_intents.py`), des exemples
d'entraînement (`birds/synth/tools_v2.py`, `scripts/build_tools_mix.py`, formulés à part du banc) et des cas
d'évaluation (`scripts/bench_fuel.py`, `scripts/bench_schools.py`).

**Non vérifié en direct, et c'est le point à lever avant la mise en production.** La session qui a écrit ces outils
n'avait aucune route vers `data.economie.gouv.fr` ni `data.education.gouv.fr` (refus du proxy de sortie). Les requêtes
et la forme des réponses viennent des noms de champs publiés des deux jeux, tels que des clients réels les utilisent ;
aucune réponse n'a été enregistrée. En conséquence :

- `tests/fixtures/fuel_gazole_sample.json` et `tests/fixtures/annuaire_*_sample.json` sont des **échantillons écrits
  à la main dans la forme publiée** (champ `bird_fixture_note`), pas des réponses enregistrées ;
- la démo (`birds/web/demo_data/fuel.json`, `schools.json`, produits par `scripts/opendata_samples.py`) montre des
  stations et des établissements **fictifs, marqués `bird_sample`** : la fiche affiche « Exemple de démonstration :
  … fictifs » et la phrase de démo le dit en gras. Aucune vraie adresse ni vrai établissement n'y porte un chiffre
  inventé ;
- à faire dès que les deux hôtes sont joignables : `scripts/opendata_live.py` (cas « Prix des carburants » et
  « Annuaire de l'éducation »), puis `--record birds/web/demo_data/fuel.json` et `schools.json` pour remplacer les
  échantillons par de vrais enregistrements (le drapeau `bird_sample` disparaît avec eux), et remplacer les fixtures.

### `fuel_prices`

Le lieu est trouvé comme pour les autres fiches (commune sur geo.api.gouv.fr, adresse sur la BAN ; un code postal est
demandé tel quel sur le champ `cp`), puis **une requête** : les stations qui vendent ce carburant dans un rayon de
10 km, les moins chères d'abord (`where=distance(geom, geom'POINT(lon lat)', 10km) and <carburant>_prix is not null`,
`order_by=<carburant>_prix`, `limit=40`). Un cercle vide est redemandé une fois à 25 km, jamais plus loin. Sur un
HTTP 400, l'autre écriture du filtre (`within_distance`) est essayée une fois : laquelle des deux le portail accepte
reste à constater en direct. Rien de ce que tape la personne n'entre dans la requête : une clé de carburant fixe, cinq
chiffres ou deux nombres ; une adresse ne part vers le jeu que sous la forme d'un point arrondi à environ 100 m.

Ce que la fiche dit, et pas plus que les données :

- chaque prix avec **le jour où la station l'a déclaré** ; au-delà de 3 jours (`OLD_DAYS`) le prix est signalé
  « ancien » en toutes lettres ; au-delà de 30 jours (`MAX_DAYS`) la station est comptée et dite, jamais classée ;
- le jour seulement, jamais « il y a 25 minutes » : le flux écrit ses heures avec un suffixe `+00:00` que des
  réutilisateurs disent être l'heure de Paris ; une ancienneté à l'heure près serait une supposition ;
- adresse, commune, distance à vol d'oiseau, automate 24 h/24 ; le jeu ne publie **ni enseigne ni nom de station** :
  aucun n'est affiché, et le modèle a consigne de n'en inventer aucun ;
- sans carburant nommé, le gazole est montré et la fiche comme la réponse le disent ; « essence » se lit SP95-E10 ;
- cache : 10 minutes (le rythme du flux) ; les réponses ne sont pas gardées dans le cache de réponses.

Limites : seulement ce que les stations déclarent au flux officiel ; pas d'historique, de moyenne, de prévision, de
coût de trajet, de fioul ni de bornes de recharge (veto) ; pas de marque. Banc : `fuel` 50/50, `fuel_veto` 50/50,
`fuel_cross` 1 801/1 801.

### `find_school`

La commune est trouvée par son nom (code INSEE ; Paris, Lyon et Marseille par leurs arrondissements), un code postal
est demandé tel quel, puis **deux requêtes** : le décompte par `type_etablissement` et `statut_public_prive`
(`group_by`), qui donne les chiffres de la fiche **et l'orthographe propre de l'annuaire** pour chaque type ; puis la
liste demandée (un type, un secteur, ou tout), par ordre alphabétique, 50 au plus, filtrée sur ces mots-là et jamais
sur un mot deviné (un filtre sur un type mal orthographié répondrait « aucune école » là où il y en a vingt). Les
maternelles et élémentaires se lisent sur les drapeaux `ecole_maternelle` / `ecole_elementaire`.

La fiche donne ce que l'annuaire contient : nom, nature (ses mots, accents et apostrophes remis), public ou privé et
contrat, adresse, téléphone, site web (https seulement), fiche Onisep, effectif quand il est publié, état quand il
n'est pas « ouvert ». Six établissements d'abord, les autres à un clic, et le nombre restant dans l'annuaire. C'est un
annuaire : **ni classement, ni résultats, ni avis, ni carte scolaire** (de quel collège dépend une adresse) ; la
fiche le dit, et ces demandes sont refusées par le veto, comme les vacances scolaires (`work_calendar`),
l'enseignement supérieur, les écoles de commerce ou de conduite. « Écoles à Versailles », sans type, reste la carte
(`find_places`) ; le modèle peut toujours choisir l'annuaire. Cache : un jour (l'annuaire est mis à jour chaque jour),
avec sa propre catégorie, à part du calendrier scolaire servi par le même hôte. Banc : `schools` 53/53,
`schools_veto` 54/54, `schools_cross` 1 798/1 798.

Mesure avant / après des deux outils (09/12/2026, `scripts/trigger_bench.py`) : 29 297/29 297 → 33 150/33 150, toutes
les lignes à 0 manqué et 0 faux, dont `native_not_file_job` 90/90. Catalogue : 6 827 → 7 284 caractères (FR), 6 656 →
7 097 (EN), soit environ +120 jetons ESTIMÉS (pas de tokenizer ici). Statique : +31,9 ko, chargés seulement avec les
fiches. Tests : `tests/test_fuel.py`, `tests/test_schools.py`, `tests/js/fuel.test.mjs`, `tests/js/schools.test.mjs`.
Captures regardées (démo, 360 px sombre et 1 280 px clair, français et anglais) : pas de défilement horizontal, rien
ne déborde, aucun tiers contacté, aucune erreur de page.

## Non vérifié

- `fuel_prices` et `find_school` en direct : les deux hôtes étaient injoignables (voir la section ci-dessus) ; fixtures
  et démo sont des échantillons étiquetés, à remplacer par des enregistrements réels.
- Faits Wikidata et images Commons en direct de façon répétée : la sortie partagée de l'environnement reçoit des 429 ;
  la fiche Unesco de la démo a été enregistrée lors d'une fenêtre où Wikidata a répondu (faits, sans image).
- Le commentaire de tendance écrit par le modèle sous un graphique (sens d'un écart) n'est pas contrôlé.
- La mesure du routeur sur le jeu complet, et l'effet de l'entraînement (`build_tools_mix.py`) : pas de fine-tuning ici.

## Tests

`tests/test_opendata.py` (outils sur réponses enregistrées, hôtes, plafond, cache, 429, ancrage, veto, indices,
image signée, démo), `tests/js/opendata.test.mjs` (parité FR/EN des textes, grille, compte à rebours, demandes
suivantes, copie), `scripts/trigger_bench.py` familles `opendata` (118) et `opendata_cross` (394 « non » des autres
familles), `scripts/opendata_ui_smoke.js` (11 demandes × 360 / 1 280 px × clair / sombre : fiche, source et licence
liées, pas de défilement horizontal, aucun tiers contacté, aucune erreur CSP ; « Pour continuer » lance la fiche
suivante).

### Qualité de l'air : en attente (09/12/2026)

`air_quality` n'est offert sur un déploiement que si `BIRD_AIR_QUALITY=1` : l'API gratuite d'Open-Meteo est réservée
à un usage non commercial. Décision du propriétaire en attente (offre payante ou instance auto-hébergée, par exemple
sur Railway avec les jeux CAMS). Sans la variable, l'outil et sa fiche ne sont ni proposés ni annoncés.
