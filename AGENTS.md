# Interface de Bird

À chaque évolution de l’interface, vérifier que l’action principale reste facile à trouver sur téléphone et ordinateur. Ouvrir les détails techniques à la demande. Garder la même action et le même vocabulaire dans le chat, les projets et les documents.

Pour le chat, lancer `.venv/bin/python -I scripts/check_chat_ux.py --shots /tmp/bird-ux` avant la publication et examiner les captures des parcours modifiés. Le script démarre et arrête une démo locale. Il demande Node, Playwright et Chromium. Vérifier aussi les parcours propres à l’écran modifié en français et anglais, au clavier et au tactile, en thème clair et sombre.

Contrôler le retour après fermeture d’un menu, le défilement, la place du clavier, les libellés longs et les erreurs. Préserver la saisie et le contexte en cas d’annulation. Distinguer les scénarios simulés des essais réalisés avec les services connectés.
