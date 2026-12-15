# Gmail et Google Agenda dans le brief du matin

La publication est désactivée par défaut. Seuls les comptes connectés voient les services publiés par l’administrateur. Tant que le serveur ne confirme pas leur disponibilité, les cartes, le filtre du brief et les suggestions de personnalisation restent masqués. La météo et les actualités restent accessibles.

Dans **Connecteurs → Brief du matin**, choisissez Gmail ou Google Agenda, puis **Connecter**. Chaque source demande son propre accord. Se connecter à Bird avec Google ne donne accès à aucune de ces données.

Demandez par exemple « Prépare mon brief du matin à Lyon ». La carte conserve la météo et les actualités. Quand elle est visible, Bird y ajoute les sources autorisées.

| Source | Aujourd’hui | Demain |
| --- | --- | --- |
| Google Agenda | Jusqu’à huit événements de l’agenda principal, dans l’ordre du jour | Événements de demain |
| Gmail | Jusqu’à cinq messages non lus dans la boîte de réception, avec expéditeur, objet et date | Aucune consultation |

Bird écarte les invitations annulées et celles que vous avez refusées. Cliquer sur un titre ouvre Google. Bird ne lit ni le corps des e-mails ni leurs pièces jointes et ne marque aucun message comme lu. Il ne modifie aucun événement. Si une source échoue, l’autre reste disponible.

**Gérer mes sources** permet de masquer une source sans perdre son autorisation ou de la déconnecter de Bird. La déconnexion supprime ses jetons chez Bird. La [révocation complète chez Google](https://myaccount.google.com/connections) peut retirer les deux accès à la fois.

## Activer le service

1. Vérifier la configuration des comptes Bird, de la clé de chiffrement, du coffre et de l’adresse publique HTTPS `BIRD_PUBLIC_URL`. Appliquer les migrations Supabase du dépôt, dont `0019_chat_connectors.sql` et `20261215202000_personal_brief.sql`.
2. Dans Google Cloud, activer [Gmail API](https://console.cloud.google.com/apis/library/gmail.googleapis.com) et [Google Calendar API](https://console.cloud.google.com/apis/library/calendar-json.googleapis.com). Configurer l’écran de consentement et les utilisateurs de test.
3. Créer un [client OAuth de type Application Web](https://console.cloud.google.com/auth/clients) dédié au brief. En production, enregistrer exactement `https://www.askbird.io/api/personal/google/callback` comme URI de redirection. Utiliser un client distinct pour les essais hors production.
4. Dans **Administration → Réglages sécurisés → Google · Brief du matin**, renseigner l’identifiant et le secret du client. Le contrôle vérifie leur format et l’URL de retour localement. Les variables serveur `BIRD_GOOGLE_CLIENT_ID` et `BIRD_GOOGLE_CLIENT_SECRET` ont priorité sur le coffre. Ne jamais déposer de secret dans Git ou le chat.
5. Choisir les sources à publier dans la même rubrique et enregistrer. L’identifiant et le secret seuls ne publient rien. La variable serveur facultative `BIRD_GOOGLE_BRIEF` a priorité sur le coffre. Elle accepte `off`, `calendar`, `gmail` ou `both`. Les autres instances relisent le coffre dans un délai normal d’une minute.
6. Avec un compte de test, autoriser chaque service, vérifier le contenu prévu, masquer une source puis déconnecter l’autre. Contrôler que les informations privées disparaissent aussi dans un second onglet. Tester ensuite l’expiration et la reconnexion. Sans configuration, le brief public reste utilisable.

Google classe [gmail.metadata](https://developers.google.com/workspace/gmail/api/auth/scopes) comme accès restreint. Pour [Google Agenda](https://developers.google.com/workspace/calendar/api/auth), Bird demande uniquement `calendar.events.readonly`. Vérifier les obligations de validation de l’application et d’évaluation de sécurité applicables avant une ouverture au public.

## Confidentialité et tests

Seule la dernière carte du jour ou du lendemain dans le chat connecté charge ces informations à la demande. Les rubriques privées ne font partie ni du message envoyé au modèle, ni des outils MCP, ni du contenu enregistré, copié ou partagé par Bird. Les résultats restent en mémoire et les réponses HTTP portent `private, no-store`. Les jetons sont chiffrés séparément par compte et par source. Un marqueur chiffré sans jeton réserve la première autorisation. La base refuse un retour OAuth tardif si le compte a modifié ou retiré cette connexion entre-temps. Ces deux emplacements ne réduisent pas la limite des 20 connecteurs MCP.

Les tests suivants utilisent des données fictives. Ils ne valident pas la configuration du client chez Google.

```sh
.venv/bin/python -I -m pytest -q tests/test_personal_google.py tests/test_personal_data.py tests/test_personal_brief.py tests/test_vault.py
.venv/bin/python -I scripts/check_chat_ux.py --shots /tmp/bird-ux --only personal_brief
```

Le test `tests/test_personal_brief_sql.py` vérifie la séparation des comptes, la concurrence entre
deux autorisations et le quota de connecteurs. Utiliser uniquement une base PostgreSQL jetable
avec les migrations indiquées dans le fichier et `BIRD_TEST_PG` pointant sur cette base.
