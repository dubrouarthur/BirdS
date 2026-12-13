---
name: bird-web-patterns
description: "Exemples HTML/CSS facultatifs hors ligne pour navigation multipage, magazine, sommaire et comparatif."
---

# Motifs web facultatifs
Choisis, combine ou ignore ces exemples fictifs. Adapte les textes, couleurs, liens et identifiants. Sur chaque page, relie le CSS commun, place aria-current sur le bon lien et donne un titre distinct. Sur une seule page, préfère des ancres existantes. Vérifie le passage entre les pages et le retour. Contrôle le rendu des éléments visés après modification. Un jeton CSS inutilisé ne change rien.

## Site multipage, accès direct au contenu et page active
```html
<a class="skip" href="#content">Aller au contenu</a>
<nav class="routes" aria-label="Navigation principale">
  <a aria-current="page" href="index.html">Accueil</a>
  <a href="guide.html">Itinéraires</a><a href="journal.html">Carnet</a>
</nav>
<main id="content" tabindex="-1"><!-- Contenu de la page --></main>
<style>
.skip:not(:focus){position:absolute;clip-path:inset(50%)}
.routes{display:flex;flex-wrap:wrap;gap:0 1.25rem;padding:0 5%;background:var(--banner,#183e39)}
.routes a{display:flex;align-items:center;min-height:44px;color:var(--banner-text,white);text-decoration:none}
.routes :is([aria-current],a:hover){text-decoration:underline .15em;text-underline-offset:.35em}
.routes a:focus-visible{outline:2px solid currentColor;outline-offset:2px}
</style>
```

## Ouverture de magazine, titre fluide et paysage SVG
```html
<header class="spread">
  <div><small>Carnets de voyage</small><h1>Au fil du fleuve</h1><p>Un sentier entre les saules mène au vieux pont.</p></div>
  <svg aria-hidden="true" viewBox="0 0 320 240">
    <path fill="#f3d9aa" d="M0 0H320V240H0Z"/><circle fill="#c74a20" cx="208" cy="92" r="52"/>
    <path fill="#21514b" d="M0 82Q84 175 200 130T320 96V240H0Z"/>
    <path fill="#e1f3ea" d="M194 136Q40 155 139 177T74 240H226Q287 203 174 180T194 136"/>
  </svg>
</header>
<style>
.spread{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,18rem),1fr));gap:2rem;align-items:center}
.spread h1{font:clamp(2.4rem,6vw,5rem)/1.04 Georgia,serif;letter-spacing:-.04em;margin:.25em 0;overflow-wrap:anywhere}
.spread svg{width:100%;height:auto}
</style>
```

## Article long, sommaire latéral puis horizontal sur mobile
```html
<div class="chapters">
  <nav aria-label="Dans cette page"><a href="#walk">La promenade</a><a href="#bridge">Le pont</a></nav>
  <article>
    <h2 id="walk" tabindex="-1">La promenade</h2><p>Le chemin longe les jardins.</p>
    <h2 id="bridge" tabindex="-1">Le pont</h2><p>Depuis le pont, on aperçoit le moulin.</p>
  </article>
</div>
<style>
.chapters nav{display:flex;gap:0 1rem;flex-wrap:wrap}
.chapters a{display:flex;align-items:center;min-height:44px;color:inherit;text-underline-offset:.3em}
.chapters h2{font:2rem Georgia,serif;margin-block-end:.35em;scroll-margin-block-start:5rem}
.chapters h2:target{border-inline-start:.2em solid;padding-inline-start:.4em}
@media(min-width:48rem){
.chapters{display:grid;grid-template-columns:12rem minmax(0,62ch);gap:3rem}
.chapters nav{position:sticky;top:2rem;align-self:start;flex-direction:column}
}
</style>
```

## Comparatif lisible sur mobile, en-têtes de ligne et de colonne
```html
<table class="choices">
  <caption>Quel sentier choisir ?</caption>
  <thead><tr><th scope="col">Critère</th><th scope="col">Berges</th><th scope="col">Colline</th></tr></thead>
  <tbody>
    <tr><th scope="row">Terrain</th><td>Plat</td><td>En pente</td></tr>
    <tr><th scope="row">Vue</th><td>Moulin</td><td>Vallée</td></tr>
  </tbody>
</table>
<style>
.choices{border-collapse:collapse;table-layout:fixed;width:100%;text-align:start}
.choices caption{text-align:start;font:bold 1.45rem Georgia,serif;margin-block-end:1rem}
.choices :is(th,td){text-align:start;overflow-wrap:anywhere;padding:.8em .4em;border-bottom:1px solid}
.choices thead{background:var(--banner,#183e39);color:var(--banner-text,white)}
</style>
```
