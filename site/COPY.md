> **Décision du 2 décembre 2026** : les estimations d'énergie et d'eau par requête (et les comparaisons chiffrées à ChatGPT
> ou Gemini) ne sont plus publiées. Elles sont retirées de ce fichier comme des pages ; la sobriété se dit en qualitatif.
> Blocs publiés à jour : section « Sobriété sans chiffres par requête » en fin de fichier.

> **Obsolète (refonte promotionnelle, novembre 2026)** : les pages HTML font foi ; ce fichier décrit l'ancienne version du site. Règles éditoriales à jour : voir README.md.

> Note : le texte publié fait foi (pages HTML). Ce fichier reprend les corrections de relecture principales ; titres, sections « Ce que fait Bird », limites et précautions d'Empreinte ont été resserrés dans les pages.

# Bird Models — copy du site corporate

Document de référence pour tout le texte du site. Français d'abord, anglais ensuite.
Règle : aucun fait hors de la liste vérifiée. Chaque chiffre est donné avec sa méthode.
Le site lui-même doit respecter la promesse : léger, sans traceur, sans requête externe.

---

## 0. Plateforme de marque

**Positionnement (interne)**
Pour les équipes qui veulent un assistant de travail utile sans dépense démesurée, Bird S 4B est un petit modèle de 4 milliards de paramètres, conçu en France, qui fait le travail courant — mails, documents, recherche — et montre ce que chaque réponse a coûté. Là où le secteur grossit par réflexe, Bird Models choisit la taille juste, mesure, et le dit.

**Credo** — « Nous créons de tout petits modèles, performants et sobres, plutôt que toujours plus gros. »

**Signature** — « Petit par conviction. »

**Ton** — Phrases courtes. Concret avant abstrait. Chaleureux, un peu audacieux, jamais moralisateur. On prouve, on ne proclame pas. On dit ce qu'on ne sait pas.

**Trois mots** — Juste. Sobre. Franc.

**À ne jamais écrire** : « le meilleur », « révolutionnaire », « zéro impact », « vert », « hébergé en France », « données en France », le nom du modèle de base, des dates de feuille de route.

---

# VERSION FRANÇAISE

## Navigation (FR)

- Logo : Bird Models
- Liens : La philosophie · Notre démarche · Empreinte · Contact
- Langue : EN
- Bouton : **Essayer Bird**

---

## Page 1 — Accueil : « La philosophie »

`<title>` Bird Models — Petit par conviction
`meta description` Bird Models conçoit de tout petits modèles d'IA, performants et sobres. Bird S 4B, assistant de travail en français et en anglais, montre ce que coûte chaque réponse.

### Hero

Surtitre : Bird Models · conçu en France

# Petit par conviction.

Nous créons de tout petits modèles, performants et sobres, plutôt que toujours plus gros.

Bird S 4B est un assistant de travail de 4 milliards de paramètres. Il rédige, il cherche, il prépare vos fichiers. Et il vous dit ce que ça a coûté.

[Essayer Bird]  ·  Lire notre démarche →

Visuel : capture `welcome` (écran d'accueil de Bird).
Texte alternatif : « Écran d'accueil de l'assistant Bird. »

### Le problème — « Toujours plus gros »

## Toujours plus gros. Pour quoi faire ?

La course dominante de l'IA va vers toujours plus gros : plus de paramètres, plus de calcul.

Pourtant, l'essentiel de nos journées tient en tâches simples. Répondre à un mail. Mettre une facture dans un tableau. Préparer cinq diapositives. Trouver une source.

Pour ça, on n'a pas besoin d'un géant. On a besoin d'un outil juste.

### Notre réponse

## La bonne taille, pas la plus grande.

Bird S 4B part d'un modèle ouvert sous licence Apache 2.0. Nous l'avons spécialisé pour le travail de bureau, en français et en anglais.

Le calcul nécessaire pour écrire un mot croît avec la taille du modèle. Avec 4 milliards de paramètres actifs contre environ 400 milliards pour un grand modèle dense, Bird demande en théorie environ 100 fois moins de calcul par mot généré.

En théorie seulement : ça ne se traduit pas un pour un en énergie. Nous le disons, et nous mesurons le reste.

### Nos principes

## Cinq principes. Une preuve pour chacun.

**1. Petit d'abord.**
On commence par le plus petit modèle qui fait le travail.
*Preuve : 4 milliards de paramètres. Le dernier entraînement a consommé 1,8 kWh mesurés sur un seul GPU.*

**2. Chaque réponse a un prix, et on l'affiche.**
Pas de dépense invisible.
*Preuve : sous chaque réponse, Bird montre les tokens, le temps de calcul et une estimation d'énergie d'après les tokens, avec sa fourchette et ses sources.*

**3. Rien de superflu par défaut.**
Le mode « Réflexion » existe, mais il est coupé tant que vous ne l'activez pas : il coûte plus.
*Preuve : le serveur se met en veille quand personne ne l'utilise.*

**4. Vous gardez la main.**
Bird propose. Vous décidez.
*Preuve : il rédige vos mails mais ne les envoie jamais. Il demande votre accord avant d'agir après un contenu suspect.*

**5. On dit ce qu'on ne sait pas.**
Un petit modèle se trompe plus qu'un très grand. Nous préférons l'écrire ici que vous le laisser découvrir.
*Preuve : le produit l'écrit en clair : Bird est un petit modèle, il peut se tromper. Relisez ce qui compte.*

### Ce que fait Bird

## Ce que Bird fait aujourd'hui.

Tout ce qui suit fonctionne dans le produit. Captures réelles.

**Des présentations, prêtes à ouvrir.**
Bird crée des fichiers PowerPoint, Word et Excel, avec un aperçu avant de télécharger.
Visuel : `real-slides` — alt : « Bird génère une présentation PowerPoint avec aperçu. »

**Des documents, pas des brouillons perdus.**
Une note, un compte rendu, un courrier : Bird produit un vrai fichier Word.
Visuel : `real-document` — alt : « Document Word créé par Bird, avec aperçu. »

**Une photo de facture devient un tableau.**
Bird lit les images et les documents joints. Il montre les étapes suivies et cite le fichier source.
Visuel : `image` — alt : « Bird transforme la photo d'une facture en tableau, avec ses étapes et sa source. »

**Vos pièces jointes, lues pour vous.**
Déposez un document : Bird le résume, en extrait l'utile, répond à vos questions dessus.
Visuel : `attachments` — alt : « Documents joints à une conversation avec Bird. »

**Le web, avec ses sources.**
Bird cherche en ligne et cite d'où vient l'information. S'il repère des instructions cachées dans une page, il le signale et vous demande confirmation avant d'agir.

**Des mails, jamais envoyés à votre place.**
Bird rédige. Vous relisez, vous envoyez.

**Dans la poche aussi.**
Prenez une photo, posez la question.
Visuel : `mobile-photo` — alt : « Bird sur mobile, à partir d'une photo. »

### Nos limites, sans détour

## Ce que Bird ne fait pas aussi bien.

Bird est petit. Il fait plus d'erreurs que les très grands modèles.

Il peut se tromper sur un calcul. Il lui arrive d'inventer un détail, comme un lien.

Alors relisez ce qui compte. C'est vrai pour tout assistant. Chez nous, c'est écrit.

### Empreinte — teaser

## Ce que coûte une réponse.

*[Retiré le 2 décembre 2026 : estimations d'énergie et d'eau par requête et comparaisons chiffrées, jugées pas assez fiables. Voir README.md, « Règles éditoriales ».]*

Bird consomme moins d'énergie : un petit modèle calcule moins à chaque mot. Chaque réponse affiche dans Bird une estimation de ce qu'elle a coûté.

→ Voir la méthode complète

Visuel : capture `report` — alt : « Écran Empreinte de Bird : tokens, temps de calcul et énergie estimée d'une conversation. »

### Prochaines étapes

## Prochaines étapes.

Ce sont des intentions, pas des promesses datées.

- **Encore plus petit.** Un modèle plus léger pour les tâches simples.
- **Chez vous.** Une version quantifiée, capable de tourner en local.
- **Plus de français métier.** Davantage de données d'entreprise en français.
- **Une meilleure recherche.** Des recherches web plus solides, toujours citées.

### CTA final

## Essayez la bonne taille.

Bird S 4B est prêt pour vos mails, vos fichiers et vos recherches. Vous verrez ce que chaque réponse coûte.

[Essayer Bird]

---

## Page 2 — « Notre démarche »

`<title>` Notre démarche — Bird Models
`meta description` Petits modèles, mesures réelles, honnêteté sur les limites et une base ouverte : comment Bird Models construit Bird S 4B.

# Notre démarche.

Construire petit demande plus de rigueur, pas moins. Voici comment nous travaillons.

### 1. Des petits modèles, choisis exprès

## Partir du besoin, pas de la taille.

On ne se demande pas « quel est le plus gros modèle possible ? ». On se demande « quel est le plus petit qui fait bien ce travail ? ».

Bird S 4B compte 4 milliards de paramètres. Il est spécialisé pour le travail courant : rédiger, résumer, chercher, produire des fichiers. En français et en anglais.

Un modèle plus petit demande moins de calcul à chaque mot écrit. C'est un levier direct sur le calcul ; l'énergie dépend aussi du matériel et de l'usage.

### 2. Mesurer, puis publier

## Ce qu'on ne mesure pas, on ne le promet pas.

- **Entraînement** : la version actuelle a consommé 1,8 kWh, mesurés sur le GPU (1 × NVIDIA L40S, 5 h 26).
- **Génération** : *[chiffre retiré le 2 décembre 2026]*
- **Dans le produit** : chaque réponse affiche ses tokens, son temps et une estimation d'énergie d'après ses tokens.

Nous testons aussi la qualité. Notre banc d'essai interne compte 1 369 cas automatiques, notés de 0 à 1 :

| Ce qu'on teste | Score |
|---|---|
| Appel d'outils | 0,89 |
| Sortie JSON valide | 0,98 |
| Concision | 0,97 |
| Résistance aux instructions cachées | 1,00 |
| Réponse dans la langue de l'utilisateur | 1,00 |

*Banc d'essai interne. Ces scores mesurent nos cas, pas tous les usages.*

### 3. Honnêtes sur les limites

## Un petit modèle se trompe plus. On le dit.

Bird fait plus d'erreurs que les très grands modèles. Il peut se tromper sur un calcul ou inventer un détail.

Nous ne le cachons pas : le produit l'écrit en clair, « Bird est un petit modèle : il peut se tromper ». Et le produit est conçu pour que vous gardiez la main :

- il montre ses étapes ;
- il cite ses sources ;
- il rédige les mails sans jamais les envoyer ;
- il signale les instructions cachées dans une page web et demande confirmation avant d'agir.

### 4. Une base ouverte

## Construit sur l'ouvert.

Bird S 4B part d'un modèle ouvert, publié sous licence Apache 2.0. Nous l'avons ensuite spécialisé.

Partir d'une base ouverte, c'est éviter de refaire un entraînement complet. C'est aussi s'appuyer sur un travail que d'autres peuvent examiner.

### 5. Sobre par défaut

## Le réglage le plus économe est le réglage d'origine.

- Le mode « Réflexion » est coupé par défaut, parce qu'il coûte plus.
- Le serveur se met en veille quand personne ne l'utilise.
- Vos conversations restent dans votre navigateur.

### Qui nous sommes

## Une équipe française.

Bird Models est une équipe française. Bird S 4B est conçu en France.

[Essayer Bird]

---

## Page 3 — « Empreinte »

`<title>` Empreinte — Bird Models
`meta description` Méthode, mesures et comparaisons sourcées : ce que consomment l'entraînement et les réponses de Bird S 4B, et les limites de ces chiffres.

# Empreinte.

Nos chiffres, comment on les obtient, et ce qu'ils ne disent pas.

### Notre méthode

## Comment on compte.

**Dans le produit.** Chaque réponse affiche trois choses : les tokens lus et écrits, le temps de calcul, et une estimation d'énergie.

Cette estimation part des tokens lus et écrits. *[Retiré le 2 décembre 2026 : estimations d'énergie et d'eau par requête et comparaisons chiffrées, jugées pas assez fiables. Voir README.md, « Règles éditoriales ».]*

**Où ça tourne.** Le modèle est servi depuis AWS, région us-east-1. Conçu en France, oui ; hébergé en France, non. Vos conversations, elles, restent dans votre navigateur.

### Nos chiffres

## Ce que nous avons mesuré.

| | Valeur | Méthode |
|---|---|---|
| Entraînement de la version actuelle | **1,8 kWh** | Mesuré sur le GPU. 1 × NVIDIA L40S, 5 h 26. |
| Génération | *[retiré le 2 décembre 2026]* | |

### Le calcul par token

## Pourquoi la taille compte.

Le calcul nécessaire pour générer un token croît avec le nombre de paramètres actifs. Bird en a 4 milliards. Un grand modèle dense peut en avoir autour de 400 milliards.

Soit environ **100 fois moins de calcul par token, en théorie**.

En pratique, l'énergie ne suit pas un pour un : le matériel, le taux d'occupation, la longueur des réponses et l'infrastructure changent tout. Ce ratio indique une direction, pas une économie garantie.

*[Retiré le 2 décembre 2026 : estimations d'énergie et d'eau par requête et comparaisons chiffrées, jugées pas assez fiables. Voir README.md, « Règles éditoriales ».]*

[Essayer Bird]

---

## Section — « Contact »

## Écrire à l’équipe Bird.

Une question, un projet ou un problème avec Bird ? Dites-nous ce dont vous avez besoin.

Pour recevoir une réponse, laissez votre adresse e-mail.

**Envoyer le message →** (formulaire de l’accueil, ouvert selon `/api/contact`).
**Nous écrire →** (lien e-mail si une adresse publique est configurée).

---

## Pied de page (FR)

Bird Models · Équipe française · Bird S 4B conçu en France
Petit par conviction.

Cette page pèse **[XXX] Ko**. Mesuré, pas estimé. Aucun traceur, aucune police externe.
*(Remplacer [XXX] par le poids réel mesuré de la page d'accueil.)*

La philosophie · Notre démarche · Empreinte · Contact · English

---
---

# ENGLISH VERSION

## Navigation (EN)

- Logo: Bird Models
- Links: Philosophy · Our approach · Footprint · Contact
- Language: FR
- Button: **Try Bird**

---

## Page 1 — Home: "Philosophy"

`<title>` Bird Models — Small by conviction
`meta description` Bird Models builds very small AI models that are capable and frugal. Bird S 4B, a work assistant in French and English, shows what every answer costs.

### Hero

Eyebrow: Bird Models · designed in France

# Small by conviction.

We build very small models, capable and frugal, instead of ever bigger ones.

Bird S 4B is a 4-billion-parameter work assistant. It drafts, it searches, it prepares your files. And it tells you what that cost.

[Try Bird]  ·  Read our approach →

Visual: `welcome` — alt: "Bird's welcome screen."

### The problem

## Ever bigger. To do what?

The dominant race in AI is towards ever bigger: more parameters, more compute.

Yet most of our working day is simple tasks. Reply to an email. Put an invoice into a spreadsheet. Build five slides. Find a source.

For that, you don't need a giant. You need the right tool.

### Our answer

## The right size, not the biggest.

Bird S 4B starts from an open model released under the Apache 2.0 licence. We specialised it for office work, in French and English.

The compute needed to write each word grows with model size. With 4 billion active parameters versus about 400 billion for a large dense model, Bird needs roughly 100 times less compute per generated token, in theory.

Only in theory: it doesn't translate one-to-one into energy. We say so, and we measure the rest.

### Principles

## Five principles. One proof each.

**1. Small first.**
We start with the smallest model that does the job.
*Proof: 4 billion parameters. The latest training run used 1.8 kWh, measured on a single GPU.*

**2. Every answer has a cost, and we show it.**
No hidden spend.
*Proof: under every answer, Bird shows tokens, compute time and an energy estimate from tokens, with its range and sources.*

**3. Nothing extra by default.**
Reasoning mode exists, but it stays off until you turn it on: it costs more.
*Proof: the server goes to sleep when nobody is using it.*

**4. You stay in charge.**
Bird suggests. You decide.
*Proof: it drafts your emails but never sends them. It asks for your go-ahead before acting after suspicious content.*

**5. We say what we don't know.**
A small model makes more mistakes than a very large one. We'd rather write it here than let you find out.
*Proof: the product says it plainly: Bird is a small model, it can be wrong. Check what matters.*

### What Bird does

## What Bird does today.

Everything below works in the product. Real screenshots.

**Slides, ready to open.**
Bird creates PowerPoint, Word and Excel files, with a preview before you download.
Visual: `real-slides` — alt: "Bird generating a PowerPoint deck with preview."

**Documents, not lost drafts.**
A memo, minutes, a letter: Bird produces a real Word file.
Visual: `real-document` — alt: "Word document created by Bird, with preview."

**An invoice photo becomes a table.**
Bird reads images and attached documents. It shows its steps and cites the source file.
Visual: `image` — alt: "Bird turning an invoice photo into a table, with its steps and source."

**Your attachments, read for you.**
Drop in a document: Bird summarises it, pulls out what matters, answers your questions.
Visual: `attachments` — alt: "Documents attached to a Bird conversation."

**The web, with sources.**
Bird searches online and cites where information comes from. If it spots hidden instructions in a page, it flags them and asks you before acting.

**Emails, never sent for you.**
Bird drafts. You read, you send.

**In your pocket too.**
Take a photo, ask your question.
Visual: `mobile-photo` — alt: "Bird on mobile, working from a photo."

### Limits

## What Bird doesn't do as well.

Bird is small. It makes more mistakes than very large models.

It can get a calculation wrong. It sometimes invents a detail, such as a link.

So check what matters. That's true of any assistant. We just write it down.

### Footprint teaser

## What an answer costs.

*[Removed on 2 December 2026: per-request energy and water estimates and numeric comparisons, judged not reliable enough. See README.md, « Règles éditoriales ».]*

Bird uses less energy: a small model computes less for every word. Every answer shows, in Bird, an estimate of what it cost.

→ See the full method

Visual: `report` — alt: "Bird's Footprint screen: tokens, compute time and estimated energy for a conversation."

### Next steps

## Next steps.

Intentions, not dated promises.

- **Even smaller.** A lighter model for simple tasks.
- **On your machine.** A quantised version that can run locally.
- **More business French.** More French business data.
- **Better research.** Stronger web research, always with citations.

### Final CTA

## Try the right size.

Bird S 4B is ready for your emails, files and research. You'll see what every answer costs.

[Try Bird]

---

## Page 2 — "Our approach"

`<title>` Our approach — Bird Models
`meta description` Small models, real measurements, honesty about limits and an open base: how Bird Models builds Bird S 4B.

# Our approach.

Building small takes more rigour, not less. Here's how we work.

### 1. Small models, on purpose

## Start from the need, not the size.

We don't ask "what's the biggest model we can run?". We ask "what's the smallest one that does this job well?".

Bird S 4B has 4 billion parameters. It's specialised for everyday work: drafting, summarising, searching, producing files. In French and English.

A smaller model needs less compute for every word it writes. It is a direct lever on compute; energy also depends on hardware and utilisation.

### 2. Measure, then publish

## If we haven't measured it, we don't promise it.

- **Training**: the current version used 1.8 kWh, measured on the GPU (1 × NVIDIA L40S, 5 h 26 min).
- **Generation**: *[figure removed on 2 December 2026]*
- **In the product**: every answer shows its tokens, its time and an energy estimate from its tokens.

We test quality too. Our internal benchmark has 1,369 automatic cases, scored 0 to 1:

| What we test | Score |
|---|---|
| Tool calling | 0.89 |
| Valid JSON output | 0.98 |
| Concision | 0.97 |
| Resistance to hidden instructions | 1.00 |
| Answers in the user's language | 1.00 |

*Internal benchmark. These scores measure our cases, not every use.*

### 3. Honest about limits

## A small model gets more wrong. We say so.

Bird makes more mistakes than very large models. It can get a calculation wrong or invent a detail.

We don't hide it: the product says it plainly, “Bird is a small model: it can be wrong”. And the product is built so you stay in charge:

- it shows its steps;
- it cites its sources;
- it drafts emails but never sends them;
- it flags hidden instructions in web pages and asks before acting.

### 4. An open base

## Built on open work.

Bird S 4B starts from an open model released under the Apache 2.0 licence. We then specialised it.

Starting from an open base means not repeating a full training run. It also means building on work others can examine.

### 5. Frugal by default

## The leanest setting is the default one.

- Reasoning mode is off by default, because it costs more.
- The server goes to sleep when nobody is using it.
- Your conversations stay in your browser.

### Who we are

## A French team.

Bird Models is a French team. Bird S 4B is designed in France.

[Try Bird]

---

## Page 3 — "Footprint"

`<title>` Footprint — Bird Models
`meta description` Method, measurements and sourced comparisons: what training and answers from Bird S 4B consume, and the limits of those numbers.

# Footprint.

Our numbers, how we get them, and what they don't say.

### Method

## How we count.

**In the product.** Every answer shows three things: tokens read and written, compute time, and an energy estimate.

That estimate starts from the tokens read and written. *[Removed on 2 December 2026: per-request energy and water estimates and numeric comparisons, judged not reliable enough. See README.md, « Règles éditoriales ».]*

**Where it runs.** The model is served from AWS, us-east-1 region. Designed in France, yes; hosted in France, no. Your conversations stay in your browser.

### Our numbers

## What we measured.

| | Value | Method |
|---|---|---|
| Training the current version | **1.8 kWh** | Measured on the GPU. 1 × NVIDIA L40S, 5 h 26 min. |
| Generation | *[removed on 2 December 2026]* | |

### Compute per token

## Why size matters.

The compute needed to generate a token grows with the number of active parameters. Bird has 4 billion. A large dense model can have around 400 billion.

That's roughly **100 times less compute per token, in theory**.

In practice, energy doesn't follow one-to-one: hardware, utilisation, answer length and infrastructure all change the result. The ratio shows a direction, not a guaranteed saving.

*[Removed on 2 December 2026: per-request energy and water estimates and numeric comparisons, judged not reliable enough. See README.md, « Règles éditoriales ».]*

[Try Bird]

---

## Section — "Contact"

## Contact the Bird team.

Have a question, a project in mind or an issue with Bird? Tell us how we can help.

Include your email address if you’d like a reply.

**Send message →** (home page form when `/api/contact` is open).
**Write to us →** (email link when a public address is configured).

---

## Footer (EN)

Bird Models · French team · Bird S 4B designed in France
Small by conviction.

This page weighs **[XXX] KB**. Measured, not estimated. No trackers, no external fonts.
*(Replace [XXX] with the real measured weight of the home page.)*

Philosophy · Our approach · Footprint · Contact · Français

---

## RSE & sobriété — blocs publiés (novembre 2026)

Textes en ligne (accueil FR/EN, juste après le héros ; repris sur Sobriété / Frugality). Aucun chiffre nouveau : uniquement les chiffres par token déjà publiés et leurs notes.

- Héros, preuves : *[preuves chiffrées d'électricité et d'eau retirées le 2 décembre 2026]* / « Conçu en France · vos données sous contrôle ».
- RSE · Sobriété — « La sobriété, par conception. » (EN « Frugal by design. ») + « Moins de calcul, moins d’énergie, autant d’efficacité. » (EN « Less compute, less energy, just as effective. »). Le credo reste dans le hero seulement. Illustration à l’échelle : surface des disques proportionnelle aux paramètres (≈ 400 Md / 4 Md).
- Chiffre en grand : environ 100× (taille, ≈ 400 Md → 4 Md ; calcul par mot « en théorie »). *[Électricité et eau retirées le 2 décembre 2026.]*
- Trois idées : « Moins de calcul, à chaque mot. » · « Léger, par conception. » (veille) · « Chaque réponse montre son empreinte. » (compteur, écran Empreinte).
- Un avantage pour votre entreprise — « Sobre, et efficace. » (EN « Frugal, and effective. » ; **déplacé : sur
  Sobriété / Frugality seulement depuis novembre 2026, retiré de l’accueil**, où « Installez Bird où vous voulez »
  vient après le héros) : Coût (entraînement pour un coût bien inférieur), Vitesse (répond vite), Conçu en France (EN « Designed in France » ; données sous votre contrôle ; ne pas écrire « souveraineté », lu comme une promesse d’hébergement), Mesurable (énergie estimée par réponse, total des conversations).
- Nos engagements — « Ce à quoi nous nous engageons. » (EN « What we commit to. »), uniquement des engagements déjà vrais et déjà formulés sur le site : Rester petit · Afficher l’empreinte · Publier nos chiffres · Garder vos données sous contrôle (conversations dans le navigateur) · Vous laisser décider (Bird n’envoie jamais vos mails à votre place) · Montrer ses sources. Le 100&#8239;% renouvelable reste un objectif 2030, dans « Nos objectifs » seulement. Typo : FR « 100&#8239;% », EN « 100% ».
- Navigation : « RSE & sobriété » / « CSR & frugality ».

## Marque — blocs publiés (novembre 2026) / Brand — published blocks (November 2026)

Le message de Bird : « Rapprocher les besoins de l’énergie disponible. » Il ouvre l’accueil (et l’accueil du chat),
porté par la légèreté, la liberté d’installer nos modèles où l’on veut (sources d’énergie variées), conçu en France.
L’échange rejoué (« Bird au travail ») suit le héros, puis la section « Vous choisissez où installer Bird » (titre varié le 3 décembre 2026 pour ne pas répéter le sous-titre du héros).

### Accueil — héros (FR)

Surtitre (micro-label, sans pastille) : Conçu en France · Bird S 4B

# Rapprocher les besoins *de l’énergie disponible.*

Léger. L’hébergement.

Un seul agent pour vos documents et votre code, sur BirdCloud ou chez vous. Demandez à BirdAgent d’ajouter une formule Excel. Il rouvre le classeur pour vérifier la modification.

[Essayer Bird →]  ·  Notre philosophie de l’énergie → (/energie)

Dessin : le soleil, le vent et l’eau reliés à Bird, le point bleu (celui de la page Énergie). Légende : « Léger, Bird va
vers l’énergie, plutôt que l’inverse. »

(3 décembre 2026, demande du fondateur : « Rapprocher les besoins de l’énergie disponible, c’est ça Bird » devient le
titre de l’accueil, avec son dessin ; « Léger. L’hébergement. » passe en sous-titre. L’échange rejoué quitte le
héros pour la section suivante.)

### Accueil — « Bird au travail » (FR)

## Petit modèle, *vrais* usages.

Un mail à écrire, une réunion à décaler : Bird prépare le brouillon, vous relisez, vous envoyez. Et chaque réponse
affiche ce qu’elle a coûté.  ·  Où installer Bird → · Apprendre avec Bird Academy →

(Décembre 2026, passe UX : le message de marque devient le héros lui-même ; le paragraphe « Chez vous ou dans le centre
de votre choix… » et le lien vers le webinaire ont quitté le héros, la section « Installez Bird où vous voulez » suit
juste dessous.)

(Les trois « preuves » sous les boutons ont quitté le héros en décembre 2026 : leurs chiffres restent dans la section
Sobriété juste après.)

### Accueil — « Installez Bird où vous voulez » (FR)

Surtitre : Liberté d’installation

## Vous choisissez *où installer* Bird.

Le même moteur BirdAgent fonctionne dans BirdCloud et sur votre infrastructure. Les outils disponibles dépendent de votre installation.

- **BirdAgent avec BirdCloud**. BirdCloud héberge et gère BirdAgent pour vous, sans installation. Si l’Atelier est activé, demandez à BirdAgent de tester votre code dans un navigateur.
- **BirdAgent sur vos serveurs**. Installez le client Python en ligne de commande. Choisissez un modèle déjà servi par vLLM ou Ollama via une API compatible OpenAI. Créez et modifiez vos fichiers Word, Excel et PowerPoint locaux.

### Les tarifs de BirdCloud

Selon votre budget, vous pourrez choisir un forfait par compte ou payer à la demande, sans abonnement.

Le prix mensuel reste fixe. La part utilisée varie selon le modèle et la tâche, par exemple rédiger 5 e-mails courts ou résumer un rapport de 30 pages.

### BirdModel en option pour les entreprises

Nous pouvons réentraîner notre modèle phare sur vos exemples métier pour l’adapter à vos documents et à votre vocabulaire. Instance dédiée à partir de 8 € HT par heure, hors adaptation sur devis.

Le client local se connecte uniquement au serveur que vous choisissez. La version compacte en ligne de commande n’inclut ni l’Atelier ni le navigateur de l’agent.
Parler de votre installation → (si le formulaire ou le lien e-mail est disponible)

### Home — hero (EN)

Eyebrow (micro-label, no pill): Designed in France · Bird S 4B

# Bringing needs closer to *available energy.*

Light. Installed wherever you want.

One agent for documents and code, on BirdCloud or your own servers. Ask BirdAgent to add an Excel formula. It reopens the workbook to check the change.

[Try Bird →]  ·  Our energy philosophy → (/en/energy)

Drawing: the sun, the wind and water linked to Bird, the blue dot (the one of the Energy page). Caption: “Light, Bird
goes to the energy, rather than the other way round.”

(3 December 2026, the founder’s request: “Bringing needs closer to available energy, that is Bird” becomes the home
headline, with its drawing; “Light. Installed wherever you want.” becomes the subtitle. The replayed exchange leaves the
hero for the next section.)

### Home — “Bird at work” (EN)

## Small model, *real* work.

An email to write, a meeting to move: Bird drafts it, you read it over, you send it. And every answer shows what it
cost.  ·  Where to install Bird → · Learn with Bird Academy →

(December 2026 UX pass: the brand message is the hero itself; the “On your premises…” paragraph and the webinar link
left the hero, the “Install Bird wherever you want” section follows right below.)

(The three proof points left the hero in December 2026: their figures stay in the Frugality section right after.)

### Home — “Install Bird wherever you want” (EN)

Eyebrow: Freedom to install

## You choose *where to install* Bird.

The same BirdAgent engine runs on BirdCloud and on your own infrastructure. The tools available depend on your setup.

- **BirdAgent on BirdCloud**. BirdCloud hosts and manages BirdAgent for you. There’s nothing to install. With the Workshop enabled, you can ask BirdAgent to test your code in a browser.
- **BirdAgent on your servers**. Install the Python command-line client. Choose a model already served by vLLM or Ollama through an OpenAI-compatible API. Create and edit local Word, Excel and PowerPoint files.

### BirdCloud pricing

You’ll be able to choose a per-account plan or pay as you go, depending on your budget.

Your monthly price stays the same. Usage depends on your model and task, whether you’re drafting 5 short emails or summarising a 30-page report.

### Optional BirdModel for businesses

We can retrain our flagship model on your business examples to match your documents and terminology. Dedicated instance from €8 per hour excluding VAT. Customisation is quoted separately.

The local client connects only to the server you choose. The compact command-line client does not include the Workshop or the agent’s browser.
Talk about your setup → (when the form or email link is available)

## Mission et ton — refonte éditoriale (décembre 2026) / Mission and tone — editorial redesign (December 2026)

Ton : une mission ambitieuse, des étapes humbles et concrètes. Phrases courtes et déclaratives, voix calme, peu
d’adjectifs, pas de liste de fonctions sur l’accueil. Fil rouge : « On change le monde, une étape à la fois. »
Les règles éditoriales du README s’appliquent sans changement (chiffres autorisés seulement, « conçu en France »).
Note : les piliers « Sobre et efficace · Conçu en France · Souverain et durable » sont la signature de marque fournie
par la direction ; ils ferment le pied de page de chaque page (décembre 2026 : « Made in France » devient « Conçu en
France », « Designed in France » en anglais, la règle de marque du projet). Dans le texte courant, on continue d’écrire
« conçu en France » et « vos données sous votre contrôle ».

Tone: an ambitious mission, humble and concrete steps. Short declarative sentences, a calm voice, few adjectives, no
feature list on the home page. Backbone: “Changing the world, one step at a time.”

### Accueil — « Notre vision » (FR), avant « Nos objectifs »

(Retirée de l’accueil le 2 décembre 2026, avec « Nos objectifs », « Nos engagements » et « Rapide » : l’accueil
passe de 13 à 9 sections ; ces textes vivent sur Démarche, Sobriété et Recherche. Gardée ici pour mémoire.)

## La bonne puissance, au bon endroit.

Une IA utile n’a pas besoin d’être démesurée. Elle doit être à la taille de la tâche, installée là où on en a besoin, et
digne de confiance.

- **Petit, exprès.** Bird S 4B compte 4 milliards de paramètres, entraînés pour le travail réel. Moins de calcul à chaque mot. → Notre démarche
- **Conçu en France.** Par une équipe française. Vos conversations restent dans votre navigateur, et Bird n’agit jamais à votre place. → Vos données
- **Sûr par conception.** Le harnais vérifie ce que le modèle affirme. Une page lue reste une donnée, jamais un ordre. → Sécurité
- **Mesuré avant d’être promis.** Chaque changement de prompt, de routage ou de modèle est mesuré avant et après, sur un jeu fixe. → Recherche

La grille des six atouts (mails, Word, fichiers, web, pièges, bilingue) a quitté l’accueil : ces points vivent dans
la galerie, les engagements et la page Sécurité.

### Home — “Our vision” (EN), before “Our goals”

(Removed from the home page on 2 December 2026, with “Our goals”, “Our commitments” and “Fast”: the home page goes
from 13 to 9 sections; these texts live on Approach, Frugality and Research. Kept here for reference.)

## The right power, in the right place.

Useful AI does not need to be oversized. It should fit the task, run where it is needed, and earn trust.

- **Small, on purpose.** Bird S 4B has 4 billion parameters, trained for real work. Less compute for every word. → Our approach
- **Designed in France.** By a team in France. Your conversations stay in your browser, and Bird never acts in your place. → Your data
- **Safe by design.** The harness checks what the model claims. A page it reads stays data, never an order. → Safety
- **Measured before promised.** Every change of prompt, routing or model is measured before and after, on a fixed set. → Research

### Appel final (accueil, Notre démarche, Sobriété) / Final call (home, Our approach, Frugality)

# On change le monde, une étape à la fois.

L’étape d’aujourd’hui s’appelle Bird S 4B. Essayez-le sur vos mails, vos fichiers et vos recherches.

# Changing the world, one step at a time.

Today’s step is called Bird S 4B. Try it on your emails, your files and your research.

### Autres retouches / Other edits

- « Bird en action » : « Cartes, graphiques, fichiers Office, code. Bird répond par le résultat lui-même. Captures de
  l’application. » / “Maps, charts, Office files, code. Bird answers with the result itself. Screenshots of the app.”
- Surtitre de la section sobriété de l’accueil : « Pourquoi des petits modèles » / “Why small models”.
- Titre de l’accueil : « Bird — Rapprocher les besoins de l’énergie disponible » / “Bird — Bringing needs closer to
  available energy” (décembre 2026 ; avant : « Rapprocher la puissance du besoin »).
- Navigation : quatre liens dans la barre (Entraîner Bird · Notre démarche · Recherche · Sobriété), le reste dans le menu
  mobile et le pied de page. Pied de page : « Petit par conviction. » puis les trois piliers.


## Recherche — page scientifique sur les petits modèles (2 décembre 2026) / Research — scientific page on small models (2 December 2026)

Pages : `recherche.html` et `en/research.html` (le HTML fait foi). Structure d'article : résumé, questions et hypothèses,
littérature, co-conception, méthode, résultats (chacun avec un encadré « Méthode » : date, n, protocole, limite),
questions ouvertes, notes de recherche datées, références numérotées.

### FR

Surtitre « Recherche · Petits modèles ». Titre : « Rendre les petits modèles *capables*. »

Notre programme : montrer qu’un modèle de 4 milliards de paramètres, conçu avec son environnement d’exécution, fait le
travail de bureau de façon fiable. Chaque résultat de cette page porte son protocole, sa date, sa taille d’échantillon et ses limites.

Chapitres : 01 Ce que nous étudions (Q1-Q3, H1-H3) · 02 Pourquoi petit (« La taille n’est qu’un levier parmi d’autres. ») ·
03 Co-conception (boucle décider → réparer, valider → exécuter → vérifier → afficher ; définitions ; quatre principes) ·
04 Méthode (« Mesurer avant de promettre. » ; trois protocoles : réel, modèle scripté, sans modèle) · 05 Résultats (5.1 à 5.5) ·
06 Questions ouvertes · 07 Notes de recherche · Références.

### EN

Eyebrow “Research · Small models”. Title: “Making small models *capable*.”

Our programme: to show that a 4-billion-parameter model, designed together with its runtime environment, does office work
reliably. Every result on this page comes with its protocol, its date, its sample size and its limits.

### Chiffres publiés et leur source / Published figures and their source

Liste à faire valider par le propriétaire : `README.md` (« Chiffres autorisés ») y renvoie pour cette page seulement.

- Banc des déclenchements : 6 872 / 6 872 le 2/12/2026, 44 jeux (familles, variantes et 7 contrôles croisés),
  1 146 cas à servir, 5 726 à ne pas servir dont 4 482 contrôles croisés (`scripts/trigger_bench.py`, lignes `_cross`) ;
  3 613 le 29/11. Aucun modèle : garde-fou, pas mesure de capacité. Écrire « cas », jamais « demandes ».
- Routage, réel, 27/11, un passage de 400 appels (`docs/HARNESS.md` §12, `docs/measures/router-eval-2026-11-27-pasted.json`) :
  familles de modules (323) modèle validé 0,966 / hybride 0,975 / règles 0,972 ; faux déclenchements 3 / 3 / 2 ;
  texte collé (11) modèle 0,545, 1,000 avec le veto (règle ajoutée ce jour-là, rejoué après), hybride 1,000, règles 0,273
  (8 faux déclenchements) ; décision Agent, 3 jeux (66) : 53/66 = 53/66, 12 faux positifs du modèle dont 10 en
  `agent_study`. « Modèle validé » = routeur après schéma, ancrage et veto : ne jamais écrire « modèle seul ».
  Ne plus publier 334 / 0,976 / 0,949 (deux passages mêlés, écart dû au texte collé). 18 / 19 erreurs
  complémentaires : sur les 389 cas de la première mesure (`router-eval-2026-11-27.json`). Strasbourg : une
  observation dans l'application le 27/11. Données ouvertes 3/3 : réel, 28/11 (`docs/OPENDATA.md`).
- Analyse de tableur, réel, 28/11 : 2/8 (règles) → 5/8 (passage 1) → 6/8 (passage 2, réglé sur ces 8 questions) ;
  règles 8/14 sur les 14 cas d'origine (`docs/HARNESS.md` §15). 2 réponses sur 8 remplacées par la phrase du harnais
  (passage 1). Choix du niveau de réflexion 7/8 sur 8 des 12 cas fixes ; justesse 7/8 = 7/8, aucun gain revendiqué ;
  reprise après budget non déclenchée sur ce jeu (§16).
- Compression, 28/11, 24 blocs × 512 jetons : Q8_0 accord top-1 97,6 ± 0,2 %, perplexité +0,08 ± 0,08 %, KL 0,0013 ;
  Q5_K_M 93,5 ± 0,3 %, +0,82 ± 0,24 %, 0,0117 ; Q4_K_M 88,7 ± 0,4 %, +1,41 ± 0,36 %, 0,0293
  (`docs/measures/gguf-kld-*.log`). Écrire « même mot suivant », jamais « qualité gardée ». Contrôle des tâches :
  Q4_K_M seulement, une tâche par type (`model_card/gguf/README.md`).
- Modèle v0 → v1, 14 suites, 1 369 cas, publiés le 28/11 (`model_card/TECHNICAL.md`), régressions comprises : cinq
  suites reculent (dont « choix du bon outil produit » en mode réflexion, 0,97 → 0,90). Jamais la colonne du modèle de
  base, ni matériel, ni énergie d'entraînement ; le tableau compare deux versions de Bird, pas l'apport de la
  spécialisation.
- Harnais avant / après : scénarios 20/52 → 52/52 (scripté, avant le 27/11) ; réel 5/12 → 7/12 (échantillonné) ;
  présentations au canevas 2/6 → 5/6 et mises en page 3,5 → 6,5 sur les 2 présentations communes (moyennes 3,5 sur 2
  et 6,2 sur 5, passage final `after3`) ; suites irréprochables 0,62 (livré) → 0,78 (ancienne invite, validation
  actuelle) → 0,86 (nouvelle invite, réglée sur ces 20 réponses) ; pages hors sujet 7/9 → 0/9, pages sur le sujet
  8/9 = 8/9 (scripté) ; suivis 43/62 → 62/62 (sans modèle) ; fichiers tronqués 3 → 0 (`docs/HARNESS.md` §13, §18.1 ;
  `docs/CANVAS.md` ; `docs/measures/*`).
- Littérature : 11 références vérifiées (Kaplan 2020, Hoffmann 2022, Sardana 2024, Hinton 2015, Ouyang 2022,
  Gunasekar 2023, Hsieh 2023, Schick 2023, Izacard 2023 (JMLR), Belcak 2025 — prise de position —, Luccioni 2024).
  Portées à garder : Hoffmann à calcul égal, ~4× plus de données, large éventail de tâches ; Gunasekar pass@1, données
  en partie synthétiques ; Hinton seul pour « la distillation transfère le savoir », Hsieh seul pour le raisonnement ;
  Izacard sur Natural Questions à 64 exemples, « près de 3 points » ; Luccioni sur les tâches étudiées, à paramètres égaux.
- Jamais sur cette page : latence, jetons par seconde, taille mémoire des cartes, nom du moteur ou du modèle de base.
---

## Bird Documents — blocs publiés (décembre 2026) / Bird Documents — published blocks (December 2026)

Accès anticipé sur invitation : aucun prix public, aucune limite chiffrée, aucune performance. Rien que ce que l’API fait.
Early access by invitation: no public price, no limits in figures, no performance claims. Only what the API does.

### Accueil — section après « Bird en action » (FR)

Bird Documents · Accès anticipé
## Vos documents, lus *par* Bird.
Une API pour extraire, interroger, résumer et lire vos PDF, Word, Excel, PowerPoint et scans. Chaque valeur est citée avec
sa page, et Bird dit ce qu’il n’a pas lu. → Découvrir Bird Documents

### Home — section after “Bird in action” (EN)

Bird Documents · Early access
## Your documents, *read* by Bird.
An API to extract, ask, summarize and read your PDF, Word, Excel, PowerPoint files and scans. Every value is cited with its
page, and Bird tells you what it did not read. → Discover Bird Documents

### Page Bird Documents (FR)

Accès anticipé · sur invitation
# Bird Documents
Une API pour lire vos PDF, Word, Excel, PowerPoint et images scannées avec le raisonnement, le harnais et la vision de Bird.
Conçu en France. [Demander l’accès] · Voir un exemple

- **Ce que fait l’API — Quatre tâches, *un* appel.** Extraire (votre schéma JSON, résultat validé, chaque valeur citée avec
  sa page) · Interroger (réponse qui cite ses pages ; « introuvable » plutôt qu’une supposition) · Résumer (points clés reliés
  aux pages lues) · Lire et OCR (texte mot pour mot, page par page, scans compris ; prévenu si certaines pages n’ont pas pu
  être lues).
- **Honnête par construction — Ce que Bird a lu, *et* ce qu’il n’a pas lu.** Couverture déclarée (calculée par le harnais) ·
  citations vérifiées · un document reste une donnée · rien n’est conservé (seule une ligne de crédits par appel : montant, type d’appel,
  référence).
- **Le harnais complet — Tout Bird, *par* API.** Raisonnement (Colibri à Albatros) · Vision · Fichiers Office en sortie ·
  Compatible SDK OpenAI (route chat/completions).
- **Exemple — Une facture, *un* JSON vérifié.** Requête curl `documents/extract` (numéro, total, IBAN, échéance) ;
  « Réponse enregistrée par nos tests, facture de test (extrait) : l’IBAN cité n’est pas sur la page, il est écarté ;
  l’échéance est absente, elle est signalée ».
- **Accès et tarif — Bêta sur invitation, *crédits* prépayés.** Crédits prépayés · tarif bêta communiqué à l’ouverture de votre
  accès, susceptible d’évoluer · clés côté serveur, révocables · documentation complète avec l’accès.
- **Appel final — Vos documents, lus *par* Bird.** Accès anticipé, sur invitation : demandez le vôtre depuis les réglages de Bird.

### Bird Documents page (EN)

Early access · by invitation
# Bird Documents
An API that reads your PDF, Word, Excel, PowerPoint files and scanned images with Bird’s reasoning, harness and vision.
Designed in France. [Request access] · See an example

- **What the API does — Four tasks, *one* call.** Extract · Ask · Summarize · Read and OCR (scans included; you are told
  if some pages could not be read).
- **Honest by design — What Bird read, *and* what it did not.** Declared coverage · verified citations · a document stays
  data · nothing is kept (only one credit line per call: amount, call type, reference).
- **The full harness — All of Bird, *through* an API.** Reasoning (Colibri to Albatros) · Vision · Office files as output ·
  OpenAI SDK compatible (chat/completions route).
- **Example — An invoice, *a* verified JSON.** curl request to `documents/extract` (number, total, IBAN, due date);
  “Response recorded by our tests, test invoice (excerpt): the cited IBAN is not on the page, so it is set aside; the due
  date is absent, so it is flagged”.
- **Access and pricing — Beta by invitation, *prepaid* credits.** Prepaid credits · a beta rate shared when your access opens,
  may change · server-side keys, revocable · full documentation with your access.
- **Final call — Your documents, *read* by Bird.** Early access, by invitation: request yours from Bird’s settings.

---

## Sobriété sans chiffres par requête (2 décembre 2026) / Frugality without per-request figures (2 December 2026)

Décision du propriétaire : les estimations d'énergie et d'eau par requête ne sont pas assez fiables pour le site. Retirés
partout (accueil, Sobriété, Recherche, FR et EN) : les valeurs en Wh et en mL par requête, les chiffres de ChatGPT et de
Gemini, les ratios « N fois moins », les barres et la goutte qui les illustraient, leurs notes de méthode, et la valeur
d'énergie visible dans les captures du compteur et de l'écran Empreinte (captures recadrées). Restent : 4 Md de paramètres,
« environ 100 fois plus petit » qu'un grand modèle dense (≈ 400 Md), les poids de page, les résultats mesurés de Recherche.

### Accueil (FR / EN)

- Sous-titre : « Un petit modèle calcule moins à chaque mot. Bird consomme moins d’énergie, se met en veille quand personne
  ne l’utilise et répond vite. Chaque réponse affiche ce qu’elle a coûté. » / “A small model computes less for every
  word. Bird uses less energy, sleeps when nobody is using it and answers fast. Every answer shows what it cost.”
- Les trois cartes chiffrées sont retirées ; les trois idées illustrées restent, la première finit par « C’est pour cela
  que Bird consomme moins d’énergie. » / “That is why Bird uses less energy.” Notes : la note sur la taille seulement.

### Sobriété / Frugality

- Chapô : « Moins de calcul à chaque mot : Bird consomme moins d’énergie. Il dort quand personne ne l’utilise, s’installe
  au plus près d’une énergie propre, et chaque réponse affiche ce qu’elle a coûté. »
- Pourquoi petit — « Moins de calcul, moins d’énergie. » / “Less compute, less energy.” : Taille (environ 100×) ·
  Veille (« en veille » quand personne ne l’utilise) · Énergie (« propre » : solaire, hydraulique, éolien).
- Le compteur — inchangé dans le texte ; captures recadrées sans valeur d’énergie, la légende dit que l’estimation
  s’affiche dans Bird.
- Énergie propre — « Installez Bird au plus près d’une énergie propre. » / “Install Bird close to clean energy.”
- Nos engagements : « Publier nos chiffres » devient « Mesurer avant de promettre. Un chiffre d’énergie n’arrive sur ce
  site qu’avec sa mesure et sa méthode. » / “Measure before we promise.”
- À mesurer — « Mesuré avant d’être promis. » / “Measured before it is promised.” : le service complet, la veille,
  chaque installation, une méthode ouverte. Placé juste après « Le compteur » (ce que le compteur estime déjà, puis ce que
  nous mesurerons ensuite) ; sommaire en cinq entrées : Pourquoi petit / Le compteur / À mesurer / Énergie propre /
  Engagements (EN : Why small / The meter / To measure / Clean energy / Commitments).
- Note sur la taille / A note on size : seule note restante.

### Recherche / Research

- Renvoi vers Sobriété : « Pourquoi Bird consomme moins d’énergie, et ce que nous mesurerons ensuite » / “Why Bird uses
  less energy, and what we will measure next”. Références de la littérature inchangées (aucune ne soutenait un chiffre retiré).

## Bird dans mon entreprise — bloc publié (7 décembre 2026) / Bird in my company — published block (7 December 2026)

Accueil FR / EN, section `#entreprises` (ancien bloc « Pour les entreprises · Bird apprend *vos* tâches. »), reprise de
la section « Bird dans mon entreprise » d’« À propos » dans l’application. Objectif : donner envie d’avoir un petit
modèle dans son entreprise. Composants existants seulement (`.biz-copy`, `.cards`, `.card`, `.ico`) : aucune règle CSS
ajoutée. Aucun chiffre, aucun client, aucun prix, aucune certification, aucun lien d’installation (Bird local est en
bêta fermée, sur invitation), aucune adresse (le lien « Nous écrire » mène au formulaire ou à la messagerie).
Les quatre étapes détaillées (Collecter, Entraîner, Évaluer, Déployer) restent sur la page « Entraîner Bird » ; ici
elles tiennent dans l’étape « Un pilote sur vos cas ». La phrase « Un petit modèle s’entraîne pour un coût bien
inférieur » passe dans l’atout « Le budget. ».

### FR

Bird dans mon entreprise · conçu en France

## Un petit modèle, *à la taille* de votre entreprise.

Commencez par une tâche récurrente, comme classer des demandes ou vérifier des devis. Un pilote sur vos exemples permet de mesurer les résultats avant le déploiement.

[Entraîner Bird sur vos tâches →] (/entrainer)  ·  Nous écrire → (si le formulaire ou le lien e-mail est disponible)

- **Les données autorisées.** Listez les pièces utiles et retirez les données sensibles qui ne sont pas nécessaires à la tâche.
- **L’hébergement.** Précisez où vos documents peuvent être traités et qui peut y accéder.
- **Le budget.** Comparez le coût du pilote au temps gagné par votre équipe.
- **Le délai de réponse.** Testez un petit dossier, puis un dossier volumineux aux heures de pointe.
- **Le format attendu.** Fournissez un exemple de document validé et les champs que Bird doit toujours renseigner.
- **Le contrôle qualité.** Gardez des dossiers à part pour le test. Comptez les erreurs et notez les corrections nécessaires.

En trois étapes :

1. **Définir la tâche.** Quels documents recevez-vous et quel résultat attendez-vous ?
2. **Tester sur vos dossiers.** Votre équipe vérifie les résultats sur des cas courants et des exceptions.
3. **Décider du déploiement.** Si le test est concluant, préparez avec nous l’installation et la prise en main par votre équipe.

### EN

Bird in my company · designed in France

## A small model, *sized* for your company.

Start with a recurring task, such as sorting requests or checking quotes. Run a pilot on your own examples to see how well Bird performs before deployment.

[Train Bird on your tasks →] (/en/training)  ·  Write to us → (when the form or email link is available)

- **Allowed data.** Identify the files you need and remove sensitive information that the task does not require.
- **Hosting.** Specify where your files can be processed and who may access them.
- **Budget.** Compare the cost of the pilot with the time saved by your team.
- **Response time.** Test a small file, then a large one at peak hours.
- **Output format.** Provide an approved sample and list the fields Bird should always fill in.
- **Quality checks.** Set aside files for testing. Count errors and record any corrections needed.

In three steps:

1. **Define the task.** What files do you receive and what should the result look like?
2. **Try it on your files.** Your team reviews results on typical examples and unusual cases.
3. **Decide on deployment.** If the pilot meets your goals, plan the rollout and onboarding with our team.

## Outils et alignement (9 décembre 2026) / Tools and alignment (9 December 2026)

Le HTML fait foi (`empreinte.html#outils`, `en/footprint.html#outils`, `recherche.html#alignement`,
`en/research.html#alignement`).

- **Sobriété — « Plus d’outils, moins de calcul. »** Ce qui consomme, c’est le texte que le modèle génère : chaque
  outil qui fait le travail (calcul exact, donnée à la source, fiche prête) laisse au modèle une phrase ou deux à
  écrire. Chaque outil ajouté réduit l’empreinte d’une réponse ; quand une demande revient, elle devient un outil.
  Aucun chiffre d’énergie tant qu’il n’est pas mesuré.
- **Frugality — “More tools, less compute.”** Same text in English.
- **Recherche — « L’alignement, par construction. »** Un assistant aligné fait ce que la personne demande, rien
  d’autre, et le montre : les consignes viennent de la personne, aucune action sans accord, ce qui est affirmé se
  vérifie, et chaque garde-fou est mesuré.
- **Research — “Alignment, by construction.”** Same text in English.
