# Éditer un document à plusieurs dans le chat Bird

13 décembre 2026 · Étude des solutions libres et contrôles sur des données de démonstration.

## Quelle version reprendre au prochain tour ?

Le fichier Office de la dernière révision enregistrée fait référence. Un script de création est utile tant qu’il décrit encore ce fichier. Dès qu’une personne a déplacé une forme, changé une cellule ou corrigé une phrase, rejouer un ancien script peut écraser son intervention. Une modification doit alors cibler la version relue, conserver les parties hors périmètre et produire une copie vérifiable. Une coupure de flux ne suffit jamais à décider qu’il faut rejouer une écriture.

La vérification porte sur trois résultats distincts.

1. **Contenu.** Relire les données, formules, notes, liens et relations dans le fichier livré. Contrôler aussi les éléments voisins qui ne devaient pas changer.
2. **Aspect.** Rendre le fichier avec une suite bureautique et inspecter les pages. Pour le web, ouvrir la version enregistrée, en mobile et ordinateur, et exécuter des gestes. Un identifiant de couleur dans le CSS et une console vide ne prouvent pas que le bandeau a changé.
3. **Réutilisation.** Faire une modification manuelle, sauvegarder, rouvrir puis vérifier l’empreinte du document reçu au tour suivant. Si plusieurs versions divergent, conserver la possibilité de reprendre le brouillon ou de repartir de la version enregistrée.

## HTML et PowerPoint

| Solution libre | Ce qu’elle permet | Choix pour Bird |
|---|---|---|
| [python-pptx](https://github.com/scanny/python-pptx) · [MIT](https://github.com/scanny/python-pptx/blob/master/LICENSE) | Création, lecture et modification des présentations. | Étendre le moteur utilisé dans l’Atelier. Sur un original, limiter les changements aux objets concernés et contrôler les parties conservées. |
| [PptxGenJS](https://github.com/gitbrent/PptxGenJS) · [MIT](https://github.com/gitbrent/PptxGenJS/blob/master/LICENSE) | Création depuis JavaScript, notamment conversion de tableaux HTML, graphiques et formes. | Candidat si Bird doit créer hors connexion depuis un navigateur. Son import de tableaux ne suffit pas pour reproduire une page HTML complète ou réviser un fichier enrichi existant. |
| [Slidev](https://sli.dev/guide/exporting#editable-pptx) · [MIT](https://github.com/slidevjs/slidev/blob/main/LICENSE) | La commande `--format pptx-editable` mesure les éléments dans Chromium puis reconstruit les objets compatibles. Des effets CSS, SVG, formules ou canevas deviennent des images. Le repli peut concerner toute la diapo. | Retenir la mesure et le contrôle visuel pour une future entrée HTML. Exposer les éléments qui perdraient leur éditabilité avant de convertir. Garder les fichiers existants dans leur format. |
| [Reveal.js](https://github.com/hakimel/reveal.js) · [MIT](https://github.com/hakimel/reveal.js/blob/master/LICENSE) | Présentations interactives web. | Utile pour une livraison web avec animations. Un graphique Office avec ses séries et ses données réclame une autre représentation. |

Pour une demande comme « deux vues du même lieu, avec les légendes et une note », l’agent peut placer deux objets `d.photo` dans une diapo `d.custom`. Chaque objet garde le fichier image embarqué. En mode `contain`, la photo tient dans son cadre. Un recadrage demandé en mode `cover` enregistre seulement les fractions de coupe dans DrawingML. Les légendes restent des zones de texte. Les graphiques, cartes et logos identifiés conservent leurs bords. Les mesures d’une image sont relues depuis les octets. L’alt et le crédit suivent la référence enregistrée.

## Word, Excel et interface web

- [python-docx](https://github.com/python-openxml/python-docx) ([MIT](https://github.com/python-openxml/python-docx/blob/master/LICENSE)) fournit la structure du document. [ProseMirror](https://github.com/ProseMirror/prosemirror-view) ([licence MIT](https://github.com/ProseMirror/prosemirror-view/blob/master/LICENSE)) est déjà présent côté web. Les corrections locales doivent préserver les liens et segments stylés inchangés. Pour les gros remplacements, il faut encore vérifier les styles et champs complexes.
- [Univer](https://github.com/dream-num/univer) ([Apache 2.0 à la racine](https://github.com/dream-num/univer/blob/dev/LICENSE)) mérite une évaluation sur la grille et les sélections. Vérifier séparément les modules d’import, export et collaboration avant de les retenir. La priorité immédiate porte sur les formules Excel natives, la fidélité des références absolues et la prévention des écrasements.
- [Tailwind](https://github.com/tailwindlabs/tailwindcss/blob/main/LICENSE), [Radix Primitives](https://github.com/radix-ui/primitives/blob/main/LICENSE) et [shadcn/ui](https://github.com/shadcn-ui/ui/blob/main/LICENSE.md) sont sous MIT. Retenir la structure des échelles de styles, la navigation clavier et des composants adaptables. Les mini-sites statiques de Bird doivent aussi fonctionner sans compilateur, sans React et sans CDN. Quatre nouveaux exemples facultatifs couvrent la navigation multipage, une ouverture illustrée, le sommaire et un comparatif.
- [Lucide](https://github.com/lucide-icons/lucide/blob/main/LICENSE) utilise ISC et certains dessins issus de Feather relèvent de MIT. Bird propose six icônes SVG locales de Lucide 1.91.0 sous ISC. L’extrait embarque la mention de licence jusque dans le ZIP. [Motion](https://github.com/motiondivision/motion/blob/main/LICENSE.md) est sous MIT. Préférer des transitions CSS pour les gestes simples et respecter la réduction des animations.
- [Apache ECharts](https://github.com/apache/echarts/blob/master/LICENSE) convient à des tableaux de bord web riches. Vérifier ses notices et limiter le paquet à la demande. Pour un classeur, garder les données et le graphique natifs modifiables.

La revue concerne les licences et fonctionnalités documentées des projets cités. Les essais exécutés portent sur le code de Bird. Les variantes HTML ne sont pas un banc comparatif exécuté dans PowerPoint. Les méthodes internes de Claude et de ChatGPT ne sont pas connues.

## Vérifications et limites

| Parcours | Résultat et preuve | Portée |
|---|---|---|
| Révision d’une présentation | [Avant et après en français et anglais](edition-agent/groupes.png). Modification de la diapo existante, conservation des groupes, liens et notes, ajout d’une photo fournie. | Vérification du XML natif et rendu LibreOffice. Georgia est inscrite dans le fichier, le poste de test a substitué Noto Serif. Les groupes pivotés sont mesurés par leur cadre englobant. |
| Correction de texte | [Rendu Word](edition-agent/word.png). Après des corrections éloignées, les liens, le gras et les zones non modifiées du tableau subsistent. Deux liens actifs vérifiés dans le PDF. | Fichiers locaux. Les champs Word complexes et les remplacements massifs restent à tester dans Microsoft 365. |
| Reprise de la conversation | Après une saisie manuelle, coupure puis réouverture, les essais Word et PowerPoint ont vérifié l’empreinte au tour suivant. La révision précédente reste accessible lorsque la reprise a expiré. | Chromium et service de démonstration. Ne pas relancer une écriture dont le résultat est incertain. |
| Mini-site multipage | [Aperçu de deux versions](edition-agent/versions.png). Une couleur déclarée mais sans effet sur le bandeau a été signalée à 360 et 1 280 px. La révision suivante a bien changé le rendu. | Reproduction synthétique avec Chromium. Le contrôle visuel est une aide, une couleur visible dans une photo ne suffit pas à conclure. |
| Kit web | [Exemple mobile](edition-agent/kit-web.png). Huit parcours hors ligne, français et anglais, clair et sombre, 360 et 1 280 px. | Les compositions et icônes sont facultatives. Les choix du créateur restent prioritaires. |
| Volet Office | [Scénario de révision](edition-agent/volet.png). Le cas Excel avec le total sélectionné en B9 calcule sept parts de budget en C2:C8. Le volet PowerPoint demande le fichier lorsque la photo manque et contrôle les changements de la diapo. | Office.js simulé. Il reste à valider ces parcours sur des hôtes Microsoft connectés avec plusieurs versions d’Office. |
| Académie | [Exercice à 320 px](edition-agent/atelier.png). Trois défis, contrôle des poids et du biais, réinitialisation et mode libre. | Le contrôle des 56 leçons a couvert le mobile français sombre et l’ordinateur anglais clair. |

### Essai avec Bird 35B Full

Le modèle réel a produit un appel de création de présentation à partir de données de démonstration. Le premier essai superposait des légendes blanches à un fond blanc. Après ajout de la primitive photo et de ses consignes, le second a séparé les deux photos et leurs légendes et a inclus la note demandée. Le code retourné a été examiné et exécuté localement sur les images de démonstration. Les deux diapositives ont été rendues dans LibreOffice. Une correction de légende par le moteur du chat a conservé les deux images et les notes après réouverture. Ce test sépare la génération réelle du modèle et la fabrication locale du fichier.

Les quatre mesures de délai avant le premier jeton sur une consigne courte donnent 1,30 et 1,96 s en séquence, puis 4,96 et 5,66 s pour deux demandes simultanées. Ce faible échantillon ne mesure pas un percentile en production. L’endpoint est configuré pour une seule séquence avec 65 536 jetons de contexte. Avant de changer ce réglage, comparer une et deux séquences sur des charges identiques avec mesure de la mémoire, des délais et des échecs. Aucune modification vLLM appliquée. Les trois endpoints étaient en pause après les essais.

### Périmètre de la livraison

La [version web en production](https://github.com/dubrouarthur/BirdS/commit/a1ffa8ff9ef0cc8f57eb3a85128f329fd03e24fe) est isolée des migrations de Studio et Projets. Elle ne modifie ni la base ni le service distant d’exécution. La sélection de tests de cette version compte 1 132 réussites Python, trois contrôles ignorés au premier passage et 156 réussites JavaScript. L’installation dans un environnement vierge depuis le cache local de paquets a réussi séparément. Sur la branche de travail, les 46 suites d’interface du chat ont réussi sur la démo locale. Ces chiffres ne s’additionnent pas avec les essais ciblés.

Les deux contrôles navigateur optionnels ont révélé un écart entre les sources de la branche de publication web et celles du service Railway. L’ancien vérificateur de la branche web perdait une capture complète en fin de délai. Railway indique que le [service déjà actif](https://github.com/dubrouarthur/BirdS/commit/9c7658ffd59cde2074bf2d0aefa27480819836f2) utilise la correction. Après [alignement du script de capture](https://github.com/dubrouarthur/BirdS/commit/cb42287c0c36fb731eacb3d999a07a76355adca9), les 13 contrôles locaux de l’Atelier passent, y compris les deux scénarios avec Chromium. Le test impliquant Qwen Code utilise le véritable client de ligne de commande et des réponses de modèle simulées. La version du service a été contrôlée dans Railway, sans relancer de session sur la machine distante.

Sur www.askbird.io, huit scripts publiés du chat, de l’Académie et du volet Office ont été comparés octet par octet. Playwright a chargé les ressources publiques par requêtes HTTPS en lecture seule. La vidéo « Une journée avec Bird » a démarré depuis la fenêtre d’accueil et dure 104 secondes. Dans l’exercice de réseau miniature, les interactions ont fait passer le score de 24 à 96 puis 11 % dans les deux langues. Le point de santé annonce toujours une durée de 240 secondes par tour. La valeur par défaut de 260 secondes du code ne décrit donc pas le budget effectivement disponible en production.

### Prochaines validations

1. Rejouer les scénarios du volet dans Excel, Word et PowerPoint web et bureau, avec modification simultanée et annulation.
2. Étendre les contrôles de reprise aux classeurs multi-feuilles contenant des tableaux croisés et des graphiques liés. Comparer les résultats recalculés dans Excel.
3. Évaluer une entrée HTML sur des cas mesurables. Compter les objets encore éditables, les découpes et les substitutions de police après une seconde sauvegarde. Comparer avec le rendu du même projet créé en natif.
4. Rejouer les scénarios sur le service d’exécution distant avec un projet de test, en vérifiant les délais, la navigation et la reprise après interruption.
