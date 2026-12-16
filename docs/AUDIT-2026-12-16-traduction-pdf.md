# Traduction des PDF illustrés — 16 décembre 2026

## Incident

Sur la version ddf96ed9 de www.askbird.io, un PDF de test d’une page contenant un titre anglais en italique donne une réponse complète sans fichier. L’outil signale une vérification impossible. La lecture pour résumé et le remplacement géométrique du texte utilisent des contrôles différents.

## Corrections et vérifications locales

- La nouvelle voie de recomposition traite les groupes graphiques imbriqués, les titres avec ombre, les italiques et les légendes tournées d’un quart de tour. Elle vérifie les zones, l’encre et les dimensions avant livraison. Un bloc trop long peut être repris une fois, sans redemander les autres.
- Deux PDF synthétiques de 3,9 Mo reproduisaient un second refus après traduction. Une fusion de lignes dans le même paragraphe est maintenant acceptée si tous les fragments de la page concordent dans l’ordre. Chaque test vérifie un appel simulé unique et rouvre le PDF.
- Après un résumé, si la langue manque, Bird la demande. Après un refus, la relance explicite reprend la langue du tour précédent uniquement si le PDF et la demande sont sans ambiguïté.
- 564 tests ciblés passent. Le chat local recompose une brochure de 8 pages en 4 lots avec 126 blocs et une traduction française de référence. Un autre essai utilise des chaînes de largeurs différentes sur 19 pages et 361 blocs en 11 lots. Ce dernier mesure la géométrie uniquement. Les textes de ces deux essais ne proviennent pas du modèle en production.
- Huit scénarios de démonstration passent dans Chromium, dont le transfert d’un PDF de 5 200 592 octets en trois parties sur écran de 360 et 1 280 pixels.

## Limites

Le fond illustré est réencodé. Les libellés inclus dans les pixels des images restent dans leur langue d’origine. Les liens ne sont pas actifs, les polices et les retours à la ligne peuvent varier. L’original reste intact. Cette voie exclut les contenus actifs, les signatures, les pages sans texte sélectionnable et les dispositions dont la visibilité ou la géométrie ne sont pas vérifiables. Les contrôles locaux ne certifient pas la qualité linguistique du modèle hébergé.

## Vérification en production et contrôle visuel complémentaire

Sur 207567ab, quatre essais sur le compte de test avec des fichiers synthétiques ont livré chacun un PDF. Le titre en italique refusé avant la correction a été traduit en 3,3 s. Les autres cas portent sur un document illustré de deux pages (3 s), un PDF de 3,9 Mo transmis en trois parties (4,7 s après transfert) et une demande de traduction après un historique de résumé simulé (2,8 s une fois la langue précisée). Les fichiers ont été rouverts. Les contrôles de la VM privée avant et après publication ont vérifié la reprise, les captures à 360 et 1 280 pixels et la suppression de la VM.

La lecture des chaînes du PDF ne révélait pas que des lettres du titre subsistaient dans les pixels du fond. Le second correctif traite les peintures de texte en double et compare la silhouette des lettres aux ombres vectorielles avant de les retirer. Un rectangle de même taille reste visible. Les chiffres d’une quantité répartie entre plusieurs objets suivent désormais la phrase. Les dates décalées d’une frise restent à leur place.

Après ces ajustements, 569 tests du dépôt et deux essais privés de recomposition passent. La brochure de 8 pages garde 126 blocs. Le livret de 19 pages en compte désormais 355 après regroupement. Le contrôle visuel de la page 6 du livret vérifie les quatre titres sur fond vert et la quantité scindée. La page 3 de la brochure vérifie les trois dates de la frise. Ces deux copies locales ne permettent pas de certifier l’identité binaire des pièces jointes de la conversation.

## 16 décembre 2026 (soir) — un fichier livré par défaut

**Décision.** Une traduction de PDF aboutit par défaut à un fichier. Un contrôle de qualité qui ne peut pas confirmer un bloc ne retient plus le document : Bird accepte, réduit le corps, ou garde le texte d’origine de ce seul bloc, puis ajoute une phrase à la réponse (« À relire : 2 passages sont restés dans la langue d’origine, pages 3 et 12. »). Les refus restent réservés à la sécurité (signature, contenu actif, texte masqué, chiffrement) et à un résultat réellement inutilisable.

**Avant** (modèle de production, banc local) : le livret illustré de 19 pages, 4 essais, 0 fichier ; la note de service de 2 pages, refus en 6,6 s. Cause dominante : les heures réécrites par le modèle (« 12h » → « 12:00 », « 16h » → « 4 p.m. ») étaient prises pour des chiffres modifiés.

**Après** (même modèle, même banc, serveur lancé depuis la branche) :

| Document | Essais | Fichiers livrés | Durée de l’étape de traduction |
| --- | --- | --- | --- |
| Livret illustré, 19 pages, 347 blocs, vers l’anglais | 5 | 5 | 39,6 s · 52,5 s · 49,0 s · 63,4 s · 87,6 s |
| Note de service, 2 pages : anglais, puis « et en allemand », puis « et en espagnol » | 3 tours | 3 | 3,9 s · 3,4 s · 2,4 s |
| PDF synthétique illustré avec lien, signets, vue d’ouverture, formulaire vide et légende tournée : anglais, allemand | 2 tours | 2 | 4,4 s · 3,6 s |
| PDF synthétique de texte avec lien et signets : anglais, chinois | 2 tours | 2 | 2,7 s · 2,9 s |
| Brochure synthétique de 30 pages A4, « en anglais et en espagnol » | 1 | 2 | 3,4 s · 4,8 s |
| Rapport synthétique de 12 photos, 4,07 Mo, vers l’anglais | 1 | 1 (2,37 Mo) | 2,3 s |

Sur le livret, 303 blocs sont traduits ; un essai garde quatre libellés d’origine et le signale, les autres n’ont aucune note. Une page de chaque copie contrôlée a été rendue en image et regardée : texte anglais en place, légendes tournées sur deux lignes lisibles. Dans un essai, le modèle a changé « 7h » en « 6:00 » : ce bloc a gardé « 7h », le reste a été livré.

**Ce qui change.**

- Les chiffres sont comparés par nature : heures (12h = 12:00 = 12 p.m. = 12 Uhr = 12点), milliers (1 350 = 1,350), dates (11 juin 2021 = 11.06.2021 = 2021年6月11日), rangs (1er = 1st), nombres en lettres (3 = three). Un chiffre réellement différent est redemandé une fois, puis le bloc garde son texte d’origine. Les citations juridiques grecques gardent le contrôle strict de l’ordre.
- Une adresse web, un nom propre ou un libellé identique dans les deux langues est accepté. Une adresse suivie d’un point final n’est plus prise pour une adresse modifiée.
- Une seule vague de corrections, jamais de boucle : au plus 3 appels et 96 blocs. Un lot illisible est redemandé une fois ; une requête interrompue n’est jamais renvoyée.
- Un bloc qui ne tient pas est essayé dans un corps plus petit, puis garde son texte d’origine. Les puces d’une police de symboles (✔, ■, ➔) sont dessinées avec un signe disponible.
- Une légende tournée d’un quart de tour peut tenir sur deux lignes ; la vérification finale contrôle que ces lignes ne se recouvrent pas.
- Les éléments passifs ne refusent plus le fichier : liens vers une adresse ou une page, signets, vue d’ouverture, formulaire vide, texte de remplacement des images, dégradés, zone de rognage, propriétés de balisage. Ils ne sont pas repris dans la copie, ce que la réponse indique.
- La voie illustrée adapte la définition du fond au nombre de pages (64 pages A4 au lieu de 23). Un PDF de texte trop lourd pour la pièce jointe est recomposé avec un fond compressé au lieu d’être refusé après le travail ; s’il ne peut pas tenir, le refus arrive avant tout appel au modèle.
- Langues : espagnol, italien, portugais et néerlandais s’ajoutent au français, à l’anglais, à l’allemand et au chinois ; plusieurs langues dans une même demande donnent une copie par langue. Les suites sans verbe (« et en allemand », « et en espagnol », « maintenant en chinois ? ») restent sur la voie de traduction, de même que « réessaie » après un refus.
- Chaque refus nomme sa cause et la suite possible : mot de passe, plus de 64 pages (avec le nombre de pages), document numérisé, texte masqué, éléments actifs, temps imparti (avec l’avancement), copie trop lourde (avec la taille).

**Mesures.** 684 tests ciblés passent (559 avant), dont 122 nouveaux dans `tests/test_pdf_translation_delivery.py` : PDF synthétiques et modèle simulé qui réécrit les heures, laisse les adresses intactes, change un chiffre ou renvoie un texte trop long. Les neuf cas de sécurité (JavaScript, lancement de programme, lien vers un fichier local, action chaînée, champ de formulaire, pièce jointe, calques, texte masqué, chiffrement) sont refusés sans aucun appel au modèle sur les deux voies.

### Limites (mise à jour)

Restent refusés, avec un message qui le dit : signatures sans emplacement vérifiable, contenus actifs, champs de formulaire remplis ou à remplir, pièces jointes, calques optionnels, texte masqué, pages tournées par l’attribut de page, texte translucide, PDF protégé, document numérisé, plus de 64 pages. Un PDF signé reçoit toujours une copie distincte, marquée comme non signée.

La mise en page des copies recomposées reste perfectible : paragraphes coupés aux passages en gras, appels de note collés au mot, alignements mêlés, léger flou sous un titre remplacé. Les liens et les signets ne sont pas recréés. Le fond illustré est limité à 2,25 Mo : au-delà de trente pages A4 très illustrées, sa définition baisse. La traduction des fichiers Word et PowerPoint garde son contrôle strict. Les suites de conversation en dehors des formulations reconnues relèvent du choix d’outil par le modèle et ne sont pas couvertes ici.

## 16 décembre 2026 (nuit) — revue de sécurité de la livraison par défaut

Une revue hostile de la branche n’a trouvé aucun élément actif dans une copie livrée. Elle a relevé cinq défauts, tous corrigés avec un test de régression chacun (`tests/test_pdf_translation_delivery.py`, section « Security review ») :

- Un paragraphe de plus de 4 000 caractères interrompait le tour après un appel payé. Il compte désormais comme texte non traduit ; un document surtout fait de tels passages est refusé avant tout appel. Un défaut imprévu se termine par un refus propre, sans fichier.
- Un texte anglais renvoyé tel quel vers l’espagnol, l’italien, le portugais ou le néerlandais était livré comme traduit. Huit mots de prose inchangés sont maintenant redemandés une fois puis signalés, pour toutes les langues cibles ; au-delà de la moitié du texte, la copie est refusée.
- La comparaison des chiffres se fait sur 24 heures (« 14h » n’est pas « 2 a.m. »), garde l’ordre des chiffres de même nature (« pages 3 et 12 » n’est pas « 12 and 3 »), garde le jour avec son mois (« le 12 décembre » n’est pas « in December »), n’accepte une date numérique inversée que si la convention de la langue l’explique, et garde le signe moins. Un bloc qui échoue garde son texte d’origine, avec la note.
- Un lien ou un signet qui porte aussi une action (lancement, fichier distant, adresse `file:` ou `javascript:`, adresse avec saut de ligne) refuse le fichier sur les trois voies, avant tout appel.
- Après une erreur de connexion, Bird n’envoie plus le reste du document au service.

Ajouts de la même passe : les domaines sans `http` et les adresses de courriel entières sont protégés ; un PDF modifiable sur place suit les mêmes règles qu’une copie recomposée avant que son texte n’atteigne le modèle (actions des signets, pièces associées, texte blanc sur blanc, hors page, microscopique ou recouvert).

Limite connue : un texte presque blanc sur fond blanc (gris à 99 %) reste lu comme du texte visible.
