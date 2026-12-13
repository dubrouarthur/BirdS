# Un environnement par projet

## Point d’entrée

Dans le chat, ouvrir **Projet de code**, choisir un projet, puis **Environnement**. Cette action ouvre la rubrique correspondante du panneau Session, même si elle était repliée. Le choix du menu prime sur un ancien aperçu de code. La consultation des réglages ne crée aucune machine.

| Disponible | Portée |
|---|---|
| Projet et branche | Le projet sélectionné. Une publication GitHub garde sa propre confirmation. |
| Terminal | Le panneau affiche les capacités et les restrictions de la machine qui répond. Pour une machine dédiée, il reprend son délai d’inactivité. |
| Accès Web de Bird | Le propriétaire choisit le mode pour les prochaines tâches du projet. La consultation de cette rubrique et l’enregistrement du mode ne démarrent aucune machine. |
| Connecteurs | Le catalogue donne accès aux connexions de la personne. Elles peuvent servir dans plusieurs projets. Les clés des connecteurs restent en dehors du terminal. |

Dans **Session → Environnement → Accès Web de Bird**, choisissez un mode puis **Enregistrer**.

- **Sur demande** est le mode initial. Demandez une recherche ou donnez un lien à lire.
- **Automatique** autorise Bird à lancer une recherche avec des mots filtrés du dernier message et à consulter les pages HTTPS publiques que vous indiquez ou que cette recherche renvoie. Des termes de votre demande peuvent donc être transmis au moteur de recherche. Pour une tâche privée, désactivez cet accès. Une consigne comme « travaille hors ligne » bloque les outils Web de ce tour.
- Pour limiter les destinations, renseignez jusqu’à huit domaines HTTPS exacts. La consultation reste sur demande. Les sous-domaines doivent figurer dans la liste.
- Désactivez l’interrupteur pour bloquer ces deux outils. Le réglage s’applique à la prochaine tâche, y compris après un changement de machine.

Le réseau du terminal est géré séparément. Session mentionne npm et PyPI quand la machine les annonce. Aucun accès SSH, port public ou secret personnalisé n’est ouvert par ces réglages. Il n’existe pas encore de confirmation interactive par domaine.

## Étapes proposées

### 1. Demande d’accès

Pendant une tâche, présenter une carte à côté de l’étape bloquée. Exemple de texte proposé pour la lecture de documentation.

> **Consulter docs.python.org ?**
>
> Bird souhaite vérifier la syntaxe de la fonction utilisée dans votre projet. Il enverra une requête de lecture à ce site.
>
> **Cette fois** · **Pour ce projet** · **Refuser**

Afficher la destination et les données qui partent avant tout appel. « Cette fois » autorise une seule opération, avec une expiration courte et une référence au compte, au projet, à la tâche et au domaine. À la reprise, exécuter au plus une fois l’opération autorisée. Un refus rend la main à l’agent pour poursuivre hors ligne ou demander un fichier.

Le serveur vérifie les droits à chaque requête et chaque redirection, y compris après une révocation. Un domaine n’inclut aucun sous-domaine implicite. Préserver les protections contre les destinations privées, les liens signés et les instructions issues du contenu lu. Le Web public de Bird et le réseau du terminal ont des contrôles distincts.

### 2. Secrets du projet

Dans la même rubrique, une entrée **Secrets** propose **Ajouter un secret**. Demander son nom, sa valeur masquée, le service destinataire et l’usage autorisé. Après enregistrement, afficher uniquement le nom, le domaine, la dernière utilisation et les actions **Remplacer** et **Révoquer**. Pour GitHub, proposer en premier la connexion existante. Ne jamais demander de coller une clé dans le chat.

Utiliser un coffre serveur chiffré avec clé de chiffrement séparée du stockage. Lier chaque version au propriétaire, au projet et à son usage. Pour les appels authentifiés, un relais ajoute l’en-tête autorisé au dernier moment, uniquement vers la destination validée. Interdire la transmission à une autre origine, le retour de la valeur par réflexion et sa copie vers les fichiers, journaux ou aperçus. La machine partagée et le modèle ne reçoivent aucun secret. Une révocation invalide aussi les tâches en attente.

### 3. Préparation reproductible

Regrouper sous **Configuration avancée** les variables non sensibles, les dépendances et la commande de préparation. Afficher les changements et le besoin éventuel d’une nouvelle machine avant application. Garder l’historique Git, construire une machine propre et vérifier son état. En cas d’échec, conserver la dernière configuration fonctionnelle. Un projet dupliqué nécessite de nouvelles autorisations.

## Critères de mise en service

- Deux comptes utilisant le même nom de projet et la même clé ne peuvent ni voir ni utiliser les accès de l’autre.
- Une autorisation expirée, déjà consommée ou révoquée bloque l’appel. Un changement de domaine exige une nouvelle décision.
- Après fermeture de l’onglet, le retour au projet retrouve la demande en attente. Un double clic ne lance aucune action en double.
- Les fichiers exportés, l’historique Git, le texte du chat, les erreurs, les aperçus et les journaux restent exempts des valeurs de test.
- En cas de saturation ou d’indisponibilité, aucun droit privé ne se transmet à la machine de secours.
- Sur téléphone et ordinateur, les détails avancés sont repliés. La destination, l’effet et le refus restent visibles dans la carte de décision.
