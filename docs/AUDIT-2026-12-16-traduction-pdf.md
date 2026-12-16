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
