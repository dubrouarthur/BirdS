# Soumissions de talks 2027 : textes prêts à coller

Même talk que PyCon DE, dans sa version accessible : pourquoi un petit modèle, en quoi il est différent, pourquoi la
DPO. Chaque soumission se fait avec votre compte sur la plateforme indiquée ; relire la page officielle avant l'envoi
(durées, pistes, champs demandés). Les diapositives du talk (en anglais) servent de base pour toutes.

Règles respectées : aucun chiffre de résultat avancé (les chiffres avant / après se rajoutent dès qu'ils sont
mesurés) ; ni matériel, ni modèle de base, ni lieu d'exécution.

| Ordre | Événement | Date limite | Où soumettre | Langue |
|---|---|---|---|---|
| 1 | PyTorch Conference Europe 2027 (Amsterdam, 8-9 avr.) | **10 janv. 2027, 23:59 CET** | https://sessionize.com/pytorch-conference-europe-2027 | EN |
| 2 | Salon Data & IA Lyon 2027 (1er avr.) | **10 janv. 2027, minuit** | https://sessionize.com/salon-data-lyon-2027/ | FR |
| 3 | Devoxx France 2027 (Paris, 7-9 avr.) | à vérifier (en 2026 : jusqu'au 11 janv.) | plateforme cfp.dev de l'édition 2027, à vérifier | FR |
| 4 | MiXiT 2027 (Villeurbanne, 22-23 avr.) | **23 janv. 2027, 23:59** | https://sessionize.com/mixit-2027 | FR |
| 5 | « Les coûts cachés de l'IA » (Paris, 10 juin) | **15 fév. 2027, 23:59 CET** | https://sessionize.com/hidden-costs-of-ai-2027 | FR, 10-15 min |

Bio courte (FR) : Arthur Dubrou est cofondateur de Bird AI, une jeune entreprise parisienne qui conçoit en France de
petits modèles de langage et l'assistant qui les utilise. La devise de Bird : rapprocher les besoins de l'énergie
disponible.

---

## 1. PyTorch Conference Europe 2027 (EN)

**Title** : Small Model, Good Habits: Teaching a 4B Model to Use Its Tools with DPO

**Track** : à choisir (post-training / applications)

**Abstract**
Why build a small language model when giant ones exist? Because a model a hundred times smaller can run where the
energy is: next to a solar farm, a dam or a wind park, or on your own computer. But a small model behaves differently:
it knows less by heart and slips more easily on formats, so it needs tools and a strict harness around it. This talk
follows Bird S, a 4-billion-parameter model designed in France, and shows how Direct Preference Optimization teaches it
good habits with its tools. The twist: the preference pairs are written by the harness itself. Every verdict it gives
(valid versus malformed call, grounded versus invented answer, justified silence versus false trigger) becomes a
chosen / rejected pair with exactly one controlled difference. We cover how we build and check the pairs (2,719 for
training, 763 held out by whole template families), the recipe (sigmoid DPO, β = 0.1, with an NLL term on the chosen
side to stop both likelihoods dropping together, LoRA adapters), and the release gate that measures every change on a
fixed benchmark of more than 20,000 cases before it ships. Beginners get the why; practitioners get a recipe they can reuse.

**Bio** : Arthur Dubrou is the cofounder of Bird AI, a Paris start-up building small language models designed in
France and the assistant that runs on them. Bird's motto: bringing needs closer to available energy.

---

## 2. Salon Data & IA Lyon 2027 (FR)

**Titre** : Petit modèle, bonnes habitudes : apprendre à une IA de 4 milliards de paramètres à se servir de ses outils

**Thème** : cas d'usage / industrialisation

**Résumé**
Pourquoi construire un petit modèle de langage quand les géants existent ? Parce qu'un modèle cent fois plus petit
peut tourner là où se trouve l'énergie : à côté d'un parc solaire, d'un barrage, ou sur un ordinateur. Mais un petit
modèle est différent : il sait moins de choses par cœur et se trompe plus facilement de format. Son rôle change donc :
plutôt que de tout répondre de mémoire, il choisit le bon outil (calendrier, itinéraire, statistiques publiques,
tableur) et un harnais vérifie chacune de ses sorties.

Ce talk raconte comment nous avons appris ces bonnes habitudes à Bird S, notre modèle conçu en France, avec la Direct
Preference Optimization (DPO). L'entraînement classique montre de bons exemples ; la DPO montre aussi ce qu'il faut
éviter, à partir de paires « cette réponse vaut mieux que celle-là ». Et ces paires sont écrites par le harnais
lui-même : appel valide contre appel mal formé, réponse tirée d'un résultat d'outil contre chiffre inventé, silence
justifié contre outil déclenché pour rien. Nous montrons enfin la règle qui rend tout cela industrialisable : chaque
changement est mesuré avant et après sur un banc fixe de plus de 20 000 cas, et une nouvelle version ne sort que si elle fait
mieux que la précédente.

Public : aucun prérequis en apprentissage automatique ; la partie technique arrive en seconde moitié.

---

## 3. Devoxx France 2027 (FR)

**Titre** : Un petit modèle et son harnais : apprendre les bonnes habitudes avec la DPO

**Format** : conférence (45 min si proposé, sinon 30 min)

**Résumé**
Un assistant fiable, ce n'est pas un modèle seul : c'est un modèle et son harnais. Chez Bird AI, nous avons fait le
choix d'un petit modèle, Bird S (4 milliards de paramètres, conçu en France), assez léger pour s'installer au plus
près d'une production renouvelable ou sur un poste de travail. Ce choix change tout : un petit modèle sait moins de
choses par cœur, il doit donc chercher plutôt que réciter, et ses erreurs sont prévisibles (une liste écrite en texte
au lieu de JSON, un nombre entre guillemets, un outil appelé pour « la météo des marchés », un chiffre qu'aucun outil
n'a renvoyé).

Nous montrons, code Python à l'appui, comment le harnais exécute les outils, valide chaque sortie par schéma JSON et
n'affiche que des résultats vérifiés ; puis comment ses verdicts deviennent des paires de préférences pour la DPO
(2 719 paires d'entraînement, 763 de test tenues à l'écart par familles entières de gabarits). Recette (DPO sigmoïde
avec terme de vraisemblance, adaptateurs LoRA), pièges (apprendre le gabarit au lieu du comportement) et porte de
sortie (banc fixe de plus de 20 000 cas, une version ne sort que si elle bat la précédente). À la fin, une idée à réutiliser
dès le lendemain : laissez votre harnais écrire vos données d'entraînement.

---

## 4. MiXiT 2027 (FR)

**Titre** : Moins de paramètres, plus de vérification : une IA sobre qui n'invente rien

**Résumé**
L'IA devient une nouvelle consommation d'énergie. Notre réponse chez Bird AI : rapprocher les besoins de l'énergie
disponible, avec un modèle cent fois plus petit qu'un grand modèle, conçu en France, qui peut s'installer à côté d'un
barrage ou d'un parc solaire et qui affiche l'empreinte de chaque réponse.

Mais la sobriété ne suffit pas : il faut aussi la fiabilité. Un petit modèle ne doit pas faire semblant de tout savoir.
Il choisit un outil, le harnais calcule et vérifie, et l'écran n'affiche que ce qui vient d'un vrai résultat. Pour
apprendre ces bonnes habitudes au modèle, nous utilisons la Direct Preference Optimization : des paires « cette
réponse vaut mieux que celle-là », écrites par le harnais lui-même (réponse ancrée contre chiffre inventé, silence
justifié contre outil déclenché pour rien). Un talk accessible sur la sobriété, l'honnêteté des réponses et la
mesure : chaque changement est vérifié avant et après sur un banc fixe avant de sortir.

---

## 5. « Les coûts cachés de l'IA et le prix de la dépendance » (FR, 10-15 min)

**Titre** : Rapprocher les besoins de l'énergie disponible : le petit modèle comme réponse au coût caché de l'IA

**Résumé**
Le coût caché d'une IA, c'est d'abord l'énergie de chaque réponse et la dépendance à des centres de calcul lointains.
Bird AI a fait le choix inverse : un modèle de 4 milliards de paramètres, environ cent fois plus petit qu'un grand
modèle, conçu en France, que l'on peut installer où l'on veut, là où l'énergie est disponible, y compris sur un poste
de travail. Chaque réponse affiche sa consommation, sourcée.

Constats concrets : ce qu'un petit modèle sait faire quand il s'appuie sur des outils (calculs exacts, statistiques
publiques sourcées, documents) plutôt que sur sa mémoire ; comment nous le rendons fiable (un harnais qui vérifie
chaque sortie, un entraînement par préférences qui lui apprend à ne rien inventer) ; et pourquoi la mesure systématique,
avant et après chaque changement, est la meilleure protection contre les promesses. Intervention en français, en
présentiel à Paris, sans argumentaire commercial.

À compléter avant l'envoi : un ou deux chiffres d'empreinte par réponse tirés du panneau Consommation, avec leur source.
