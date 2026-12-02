/*
 * Bird Models — configuration du site.
 * TRY_URL : destination de tous les boutons « Essayer Bird » / « Try Bird ».
 *   "/" : le chat Bird (le site est servi par l'application, sous /a-propos/).
 *   Remplacez par l'URL de l'application, par ex. "https://app.example.com".
 * CONTACT_EMAIL : adresse de contact. Vide (par défaut) : la section Contact, le lien « Contact » des menus et
 *   les boutons « Nous écrire » / « Parler de votre projet » restent cachés (pas de lien qui promet d'écrire sans
 *   le permettre). Renseignée (par ex. "bonjour@votre-domaine.fr") : ils apparaissent et ouvrent un mail vers elle.
 * API_OPEN : false (par défaut) : les boutons « Demander l’accès » de Bird Documents restent sur la section « Accès et
 *   tarif » de la page. true, seulement une fois l’API activée dans le déploiement (BIRD_API_ENABLED et migration
 *   Supabase appliquée) : ils ouvrent la console API de l’application (TRY_URL + #api ; l’ancienne ancre #reglages-api y mène aussi).
 */
window.BIRD_CONFIG = Object.freeze({
  TRY_URL: "/",
  CONTACT_EMAIL: "",
  API_OPEN: true
});
