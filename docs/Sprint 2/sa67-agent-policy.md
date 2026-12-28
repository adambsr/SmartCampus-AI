# SA-67 — Configuration administrative des outils et sources de l’agent

Les routes suivantes sont réservées aux administrateurs. Les modifications sont persistées dans PostgreSQL et lues par les processus backend lors des appels.

| Route | Effet |
| --- | --- |
| `GET /api/v1/admin/agent-policy/tools` | Liste les identifiants des outils déjà enregistrés et leurs états `enabled` (choix administratif) et `deployment_enabled` (drapeau de déploiement). |
| `PUT /api/v1/admin/agent-policy/tools/{tool_name}` | Modifie l’autorisation d’un outil avec le corps JSON `{"enabled": false}` ou `{"enabled": true}`. Un identifiant inconnu renvoie `404 TOOL_NOT_FOUND`. |
| `GET /api/v1/admin/agent-policy/sources` | Liste les documents officiels par identifiant avec pagination `limit` / `offset`. `published` indique un document publié et non archivé. `enabled` indique l’autorisation administrative. |
| `PUT /api/v1/admin/agent-policy/sources/{document_id}` | Modifie l’autorisation d’un document officiel avec le même corps JSON. Un document inconnu renvoie `404 DOCUMENT_NOT_FOUND`. |

## Outils

La disponibilité dépend du registre, du déploiement, de la route, de la configuration et des autorisations de l’acteur. Par exemple, autoriser `reserve_appointment` dans l’API ne suffit pas à l’utiliser si `GUIDED_ACTIONS_ENABLED` est désactivé. Le contrôle couvre également la lecture de la question courante de SA-79 depuis le chat. Le dispatcher revérifie la politique avant l’appel. Une confirmation d’action protégée relit et verrouille la configuration pendant l’exécution. Une action encore en attente présentée pour confirmation pendant que son outil est désactivé est annulée avec `403 TOOL_DENIED`.

## Sources officielles

Une source doit être autorisée, publiée et non archivée. La recherche vectorielle et le repérage des sections tarifaires consultent uniquement la version courante. Désactiver une source préserve ses fichiers et ses passages indexés. La réactiver rétablit l’accès aux passages déjà indexés pour la version courante.

Le backend revérifie les citations avant de sauvegarder une nouvelle réponse. Si une citation a été désactivée pendant la génération, l’échange échoue avec `409 GROUNDED_SOURCES_CHANGED`. Les messages antérieurs et leurs citations restent consultables selon SA-55. Les anciennes réponses qui citent une source désactivée sont exclues du contexte transmis au modèle.

## Migration

`0024_agent_policy` suit `0023_interview_eval_history`. Elle initialise la politique des outils sans restriction administrative et autorise par défaut les sources existantes. Appliquer la révision avant de déployer le backend qui la lit.

## Vérification

Les trois scénarios SA-67 ont réussi sur PostgreSQL 18 avec pgvector dans un conteneur jetable. Ils couvrent l’accès administratif, le refus d’une confirmation en attente, le verrouillage de la politique pendant l’exécution et la désactivation puis la réactivation d’une source sans réindexation. Les 130 tests de régression ciblés et les 110 tests de base de données hors ligne ont également réussi. La suite hors ligne a ignoré 23 tests qui requièrent une base de données.

### Intégration avec Ollama sur Kaggle et Neon de test

La base Neon de test a été migrée de `0018_equivalence_report` à `0024_agent_policy`. Le test a utilisé `qwen3.5:9b` pour les réponses et `qwen3-embedding:0.6b` pour les vecteurs de 1 024 dimensions. La recherche était limitée à un document synthétique.

| État de la source | Résultat dans une nouvelle conversation |
| --- | --- |
| Autorisée | Réponse correcte avec une citation du document. |
| Désactivée | `insufficient_evidence` sans citation. La citation de la conversation initiale est restée visible. |
| Réactivée | Réponse correcte avec la même citation, sans réindexation. |

Les données synthétiques ont été supprimées et leur absence a été vérifiée. La passerelle Kaggle a retourné `400` pour une requête contenant le champ `tools`. La vérification des appels d’outils avec Ollama en direct reste à faire.
