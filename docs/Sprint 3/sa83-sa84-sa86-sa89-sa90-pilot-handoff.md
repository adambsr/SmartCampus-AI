# Sprint 3 — parcours candidat, relais pour SA-100/101/102

## Contrats et périmètre

- SA-83/84 réutilisent les réponses sourcées SA-55, les outils SA-62/67, les sessions visiteurs et le transfert SA-29. Une réponse de chat ne confirme jamais une écriture métier ; seul le reçu SA-63 le fait.
- SA-89/90 réutilisent les services SA-74/75 et les propositions guidées SA-76. Le formulaire autonome et le chat appliquent les mêmes validations serveur : propriété, campagne, consentement, créneau et transaction.
- SA-86 utilise les API publiques de catalogue existantes. L'interface affiche les montants accompagnés d'une source et signale ceux qui ne sont pas confirmés. Elle utilise le nombre de versements, l'estimation et les règles déjà présents dans la réponse. Aucun endpoint ni migration n'a été ajouté.

## Scénarios de recette à reproduire

1. Sur une base PostgreSQL/pgvector **jetable** à la révision `0024_agent_policy`, créer deux établissements, un programme actif sourcé, une campagne ouverte couvrant la date courante en Tunisie et un créneau futur du même établissement. Employer exclusivement des données de test identifiées comme telles. Ne pas utiliser le seed destructif SA-18 : à `0024`, son `TRUNCATE` est refusé par la protection de l'historique d'évaluation.
2. Visiteur : ouvrir `/chat`, créer une session et envoyer une question. Avec Ollama et des sources publiées, vérifier réponse, citation cliquable, demande de précision et preuve insuffisante. Sans Ollama, vérifier le message d'indisponibilité ; une réponse IA simulée prouve seulement le rendu de l'interface.
3. Depuis un programme, commencer une préinscription, s'inscrire ou se connecter, puis vérifier le retour au formulaire avec le programme présélectionné. Le transfert de la session visiteur exige la case de consentement et une session encore possédée ; refuser le transfert ne doit créer aucune liaison. Après transfert, vérifier l'historique et les citations, puis poursuivre le dialogue.
4. Enregistrer et modifier un brouillon. Vérifier les champs requis, le récapitulatif des valeurs sauvegardées et la case de consentement avant la soumission. Une campagne fermée, expirée ou d'un autre établissement doit bloquer la soumission. Confirmer que le statut `submitted` vient de l'API.
5. Choisir un créneau disponible pour une candidature soumise, confirmer et vérifier la référence, l'heure et l'historique provenant du reçu serveur. Faire réserver le même créneau par un autre candidat avant la confirmation : l'interface doit signaler le conflit et recharger les choix. Vérifier également les refus inter-comptes.

## Points IA et catalogue à valider avec les responsables

- Khaled : exécuter les scénarios IA réels avec les modèles et drapeaux du pilote, puis relever statut de réponse, citations, identifiants de requête, politique SA-67 et reçus d'action. La vérification locale sans Ollama ne mesure ni la qualité RAG ni l'appel réel des outils.
- Afra / SA-96 : confirmer la correspondance entre programmes, années du cursus, variantes, catégories et barèmes avant de publier des échéanciers détaillés. Le schéma `tariff` et l'API actuelle ne portent pas les dates et montants de chaque tranche ni les moyens de paiement. Corpus V3 conserve 67 fiches structurées et 138 échéanciers hors index avec des réserves documentées, dont des devises présumées et quatre échéanciers anormaux. Concevoir l'éventuelle extension additive du contrat avec SA-96 après cette validation ; vérifier alors le head Alembic avant de numéroter une migration.
- La révision de la base Neon partagée doit être vérifiée en lecture seule avant tout déploiement. Aucun scénario de cette fiche n'autorise une écriture sur Neon.
