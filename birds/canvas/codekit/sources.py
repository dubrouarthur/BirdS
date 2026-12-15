"""The documentation pack of the code kit: what Bird is shown when it writes a page (« des sources pour aider Bird »).

Two parts, both short on purpose (they go into the model's context):

- ``REF``: a concise reference of modern HTML, CSS, JavaScript and accessibility — the rules a small model forgets;
- ``APIS``: public, open, keyless APIs that pages often need, each with its licence, one example call, the fields
  to read and a tiny sample response of the same shape. The sample is what the page shows in Bird's preview: the
  preview frame has no network at all (``FRAME_CSP``: ``connect-src 'none'``, and its ``fetch`` fails at once with a
  clear message), so a page that calls an API must embed the sample, say « Aperçu hors ligne : données d'exemple »
  and read the API when published. Never a demo that breaks silently.

Each entry names its licence as the provider publishes it (documentation page in ``url``).
"""

from __future__ import annotations

APIS: dict[str, dict[str, str]] = {
    "open-meteo": {
        "fr": "météo : prévisions et températures d'un lieu (latitude, longitude)",
        "en": "weather: forecast and temperatures for a place (latitude, longitude)",
        "licence": "données CC BY 4.0 (citer « Open-Meteo »), sans clé, usage non commercial gratuit",
        "url": "https://open-meteo.com/en/docs",
        "call": "https://api.open-meteo.com/v1/forecast?latitude=48.85&longitude=2.35&current=temperature_2m,"
        "weather_code&daily=temperature_2m_max,temperature_2m_min,weather_code&timezone=auto",
        "read": "current.temperature_2m, current.weather_code (code WMO), daily.time[], daily.temperature_2m_max[]",
        "sample": '{"current":{"temperature_2m":14,"weather_code":2},"daily":{"time":["2026-12-01","2026-12-02"],'
        '"temperature_2m_max":[15,13],"temperature_2m_min":[8,7],"weather_code":[2,61]}}',
    },
    "geo-api-gouv": {
        "fr": "communes françaises : code postal, code Insee, population, département",
        "en": "French communes: postcode, INSEE code, population, département",
        "licence": "Licence Ouverte 2.0 (Etalab), sans clé",
        "url": "https://geo.api.gouv.fr/decoupage-administratif/communes",
        "call": "https://geo.api.gouv.fr/communes?nom=Lyon&fields=nom,code,codesPostaux,population&limit=5",
        "read": "[].nom, [].code, [].codesPostaux[], [].population",
        "sample": '[{"nom":"Lyon","code":"69123","codesPostaux":["69001","69002"],"population":522250}]',
    },
    "api-adresse": {
        "fr": "adresses françaises : recherche, autocomplétion, coordonnées (BAN)",
        "en": "French addresses: search, autocomplete, coordinates (BAN)",
        "licence": "Licence Ouverte 2.0 (Base Adresse Nationale), sans clé",
        "url": "https://geoservices.ign.fr/services-geoplateforme-geocodage",
        "call": "https://data.geopf.fr/geocodage/search?q=8+bd+du+port+cergy&index=address&limit=5",
        "read": "features[].properties.label, features[].properties.postcode, features[].geometry.coordinates",
        "sample": '{"features":[{"properties":{"label":"8 Boulevard du Port 95000 Cergy","postcode":"95000"},'
        '"geometry":{"coordinates":[2.06,49.03]}}]}',
    },
    "wikipedia": {
        "fr": "résumé Wikipédia d'un sujet (titre, extrait, lien)",
        "en": "Wikipedia summary of a subject (title, extract, link)",
        "licence": "textes CC BY-SA 4.0 (citer Wikipédia et l'article), sans clé",
        "url": "https://fr.wikipedia.org/api/rest_v1/",
        "call": "https://fr.wikipedia.org/api/rest_v1/page/summary/Lycaon",
        "read": "title, extract, content_urls.desktop.page",
        "sample": '{"title":"Lycaon","extract":"Le lycaon (Lycaon pictus) est un canidé d\'Afrique…",'
        '"content_urls":{"desktop":{"page":"https://fr.wikipedia.org/wiki/Lycaon"}}}',
    },
    "rest-countries": {
        "fr": "pays du monde : capitale, population, région, drapeau (emoji), monnaies",
        "en": "countries: capital, population, region, flag (emoji), currencies",
        "licence": "code MPL 2.0, données ouvertes, sans clé",
        "url": "https://restcountries.com",
        "call": "https://restcountries.com/v3.1/region/europe?fields=name,capital,population,flag",
        "read": "[].name.common, [].capital[0], [].population, [].flag",
        "sample": '[{"name":{"common":"France"},"capital":["Paris"],"population":68400000,"flag":"🇫🇷"},'
        '{"name":{"common":"Italie"},"capital":["Rome"],"population":58900000,"flag":"🇮🇹"}]',
    },
    "frankfurter": {
        "fr": "taux de change de référence de la BCE (du jour ou historiques)",
        "en": "ECB reference exchange rates (latest or historical)",
        "licence": "code MIT, données BCE, sans clé",
        "url": "https://frankfurter.dev",
        "call": "https://api.frankfurter.app/latest?from=EUR&to=USD,GBP,CHF",
        "read": "date, rates.USD, rates.GBP",
        "sample": '{"amount":1,"base":"EUR","date":"2026-11-27","rates":{"USD":1.1,"GBP":0.85,"CHF":0.95}}',
    },
    "nager-date": {
        "fr": "jours fériés d'un pays et d'une année",
        "en": "public holidays of a country and a year",
        "licence": "code MIT, sans clé",
        "url": "https://date.nager.at/API",
        "call": "https://date.nager.at/api/v3/PublicHolidays/2027/FR",
        "read": "[].date, [].localName",
        "sample": '[{"date":"2027-01-01","localName":"Jour de l\'an"},{"date":"2027-05-01","localName":"Fête du Travail"}]',
    },
}

REF: dict[str, dict[str, str]] = {
    "html": {
        "fr": "HTML sémantique",
        "en": "semantic HTML",
        "text": '<html lang="fr">, <meta name="viewport">, un seul <h1> puis <h2>/<h3> dans l\'ordre ; header, nav, '
        'main, section (avec un titre), article, footer ; <button type="button"> pour une action, <a href> pour aller '
        "ailleurs ; <label for> pour chaque champ ; <table> avec <thead>/<th> pour des données ; <time datetime>.",
    },
    "css": {
        "fr": "CSS moderne",
        "en": "modern CSS",
        "text": "Mise en page : grid (repeat(auto-fit, minmax(min(240px, 100%), 1fr))) et flex avec gap ; tailles "
        "fluides clamp() ; width: min(1100px, 100% - 32px) ; @media (max-width: 760px) pour empiler ; couleurs en "
        "variables (var(--ink), var(--bg)…) pour que le mode sombre suive ; aucune largeur fixe > 360 px sur mobile.",
    },
    "js": {
        "fr": "JavaScript du navigateur",
        "en": "browser JavaScript",
        "text": "Scripts en fin de body ; document.getElementById / querySelector puis addEventListener (jamais onclick "
        "dans le HTML, jamais eval) ; textContent pour du texte de l'utilisateur ; Intl.NumberFormat('fr-FR') et "
        "toLocaleDateString('fr-FR') ; fetch dans try/catch avec données d'exemple ; localStorage existe dans l'aperçu "
        "(en mémoire).",
    },
    "a11y": {
        "fr": "accessibilité",
        "en": "accessibility",
        "text": "Contraste 4,5:1 (le kit le garantit avec ses variables) ; focus visible ; tout se fait au clavier ; "
        'aria-label sur un bouton icône ; role="img" + aria-label sur une illustration ; aria-live="polite" pour '
        "un résultat qui change ; aria-expanded sur un menu ; aria-invalid + message sous un champ en erreur ; "
        "prefers-reduced-motion respecté.",
    },
}

# the licence in a few words, for the chat line and the footer of a page
LICENCE_SHORT = {"open-meteo": "CC BY 4.0", "geo-api-gouv": "Licence Ouverte 2.0", "api-adresse": "Licence Ouverte 2.0",
                 "wikipedia": "CC BY-SA 4.0", "rest-countries": "MPL 2.0", "frankfurter": "MIT, données BCE",
                 "nager-date": "MIT"}  # fmt: skip
