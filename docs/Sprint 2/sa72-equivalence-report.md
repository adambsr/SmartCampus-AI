# SA-72 · Rapport d’équivalence et décision humaine

Dans **Mes demandes d’équivalence**, le candidat choisit la formation, l’année et le parcours visés. Une modification effective incrémente la version du dossier et exige une nouvelle confirmation. Une fois le premier rapport créé, une autre formation exige un nouveau dossier. Les dossiers historiques gardent le périmètre par défaut de SA-71, année 1 sans parcours.

Le propriétaire peut générer le rapport après confirmation. Le backend utilise `get_confirmed_equivalence_input` et `equivalence_matching.compare`. Un résultat insuffisant est enregistré avec son diagnostic et sans taux. L’état initial du rapport est **À examiner**, que la comparaison ait produit un taux ou signalé des preuves insuffisantes.

## Revue et accès

L’écran **Revue des équivalences** est accessible depuis l’espace staff aux administrateurs. La file initiale présente les rapports courants à examiner. Un administrateur actif peut choisir **Validé** ou **Refusé** et confirmer une justification de 1 à 2 000 caractères après retrait des espaces aux extrémités. Le propriétaire voit la décision, la date et la justification immédiatement. L’identifiant du responsable est disponible dans la vue administrative.

Un rapport obsolète reste consultable avec sa décision éventuelle. Le candidat peut ouvrir un nouvel examen en générant un rapport après reconfirmation de son dossier ou après un changement de plan. Deux générations sur la même base rendent le même rapport. Une décision concurrente ou répétée reçoit un conflit si une autre décision a déjà été enregistrée.

Le propriétaire télécharge les pièces privées via SA-70. Le rapport administratif est limité aux données structurées et aux références des pièces, dont leurs pages lorsqu’elles sont connues. Les API de rapport utilisent le jeton de compte et répondent avec `Cache-Control: private, no-store`.

## Stockage et transactions

Appliquer `0018_equivalence_report` avant de déployer le backend SA-72, après autorisation explicite. Cette migration suit `0017_study_plans` et ajoute le périmètre, le rapport et la décision. Les données d’entrée, le plan officiel utilisé, les références des pièces et la sortie SA-71 sont des instantanés JSONB versionnés. La sortie conserve notamment le périmètre, la méthode, les seuils, les avertissements et les valeurs inconnues. Une ligne de décision par rapport enregistre son auteur, l’issue, le motif et l’horodatage serveur. PostgreSQL protège les deux tables contre les mises à jour et suppressions de lignes.

Les mutations verrouillent le dossier avant la formation. SA-72 prend un verrou partagé sur la ligne de formation, et le chargeur de plans prend un verrou incompatible sur cette même ligne avant de consulter ou modifier le plan. Toute opération future qui modifie les plans vérifiés doit respecter ce protocole et mettre à jour leur empreinte de contenu et leur révision. La fraîcheur compare le dernier rapport à la version confirmée, à l’identité et la révision du plan vérifié, et à la méthode et aux seuils courants. L’absence de plan vérifié constitue une base de comparaison explicite.

Le [contrat SA-5](../Sprint%201/SA-5_OpenAPI.yaml) décrit les opérations et leurs conflits. Une requête de génération répond `201` lors de l’insertion et `200` lors d’une réutilisation. Les décisions obsolètes ou déjà enregistrées répondent `409`. Les routes privées utilisent les erreurs communes et leur identifiant de requête.

## Vérification

- Les tests OpenAPI comparent le contrat en dépôt à celui de FastAPI. Le test de migration hors ligne génère le SQL SQL-first sans connexion.
- Les tests PostgreSQL opt-in utilisent une instance jetable en boucle locale avec pgvector et un schéma isolé. Ils couvrent l’héritage des dossiers confirmés, les verrous, les doublons, les rapports obsolètes et la persistance des instantanés et décisions. Utiliser un environnement de processus isolé des fichiers `.env` et des variables de connexion partagées. L’exécution qui applique les migrations locales est soumise à une autorisation séparée.

### Résultats sur la base locale jetable

Sur PostgreSQL 18.7 avec pgvector 1.0.0, les suites ont donné **104 réussites**. Elles comprennent 29 tests de migration et d’exécution SQL, 44 tests backend et 31 tests SA-71. La comparaison des lignes avant et après la migration `0017` → `0018` a confirmé la conservation des cinq plans, des 467 matières, des comptes et du dossier historique confirmé à la version 6. PostgreSQL a confirmé que la décision attendait le verrou d’un import en cours avant de renvoyer un conflit.

Sur Edge, le candidat a saisi une matière manuellement et généré un rapport via FastAPI. L’administrateur l’a validé sur mobile. Après correction et reconfirmation, le candidat a retrouvé sa décision dans l’historique et généré un nouveau rapport à examiner. Une connexion PostgreSQL ouverte après l’arrêt de FastAPI a retrouvé les deux instantanés et la décision d’origine.

## Suivi SA-71

La méthode SA-71 fournit la confiance telle qu’elle a été calculée. Pour certaines comparaisons des années 2 et 3, sa règle de confiance consulte les volumes de l’année 1. L’interface affiche l’applicabilité depuis `ComparisonScope`, y compris quand un périmètre invalide omet cet avertissement. Les codes imprimés peuvent se répéter. Les clés et pages officielles figurent dans l’instantané du plan, et une référence de page garantie pour chaque correspondance nécessiterait une extension conjointe du contrat. La confirmation de l’année d’application des plans et la politique de conservation des rapports restent à définir au niveau du projet.
