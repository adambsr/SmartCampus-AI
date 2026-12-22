# SA-55 · Réponses sourcées dans les conversations

SA-55 expose les réponses de [SA-54](sa54-grounded-answers.md) dans les conversations texte du visiteur et du candidat. L’assistant répond en français à partir des passages officiels sélectionnés par [SA-53](sa53-semantic-retrieval.md).

## Contrat HTTP

| Envoi | Autorisation |
| --- | --- |
| `POST /api/v1/conversations/{conversation_id}/messages` | Bearer de la session visiteur propriétaire. |
| `POST /api/v1/candidates/me/conversations/{conversation_id}/messages` | Bearer du compte candidat propriétaire d’une conversation transférée. |

Les deux routes attendent `{"content":"Quand commence le programme Atlas ?","content_type":"text"}`. Le champ facultatif `language` accepte `fr`, `tn`, `arabizi` ou `null`. Le serveur sélectionne les messages récents de la conversation autorisée. Le corps ne prévoit aucun historique ni filtre de recherche fourni par le client.

Les deux routes renvoient `201 MessageExchange`. La route candidat renvoyait auparavant un message seul. Les GET de détail existants restituent la même structure de message sous `messages[]`. Le champ `grounding` vaut `null` pour les réponses conversationnelles directes, les anciens messages et les messages non assistants. Le champ reste obligatoire sur la réponse de l’assistant lors de l’envoi. La clarification conserve le statut `clarification_needed` sans sources.

Pour SA-62, les liens HTTPS issus des outils du catalogue sont dédupliqués et ajoutés par le backend à `assistant_message.content`. Ils restent dans le texte rechargé dans l’historique. Une réponse de consultation du catalogue conserve `grounding: null`. Les références numérotées des documents RAG continuent d’utiliser `grounding.sources`.

Exemple avec données fictives.

```json
{
  "user_message": {
    "id": "b73970bf-29a7-44d8-9eac-5bb397aa64bb",
    "role": "user",
    "content": "Quand commence Atlas et quels sont les frais ?",
    "language": "fr",
    "created_at": "2026-12-11T12:00:00Z",
    "grounding": null
  },
  "assistant_message": {
    "id": "6889d6dd-9d93-4385-b663-3f999a803f14",
    "role": "assistant",
    "content": "Le programme Atlas commence le 14 septembre 2027 [3]. Les documents consultés ne précisent pas ses frais.",
    "language": null,
    "created_at": "2026-12-11T12:00:00.000001Z",
    "grounding": {
      "status": "answered",
      "sources": [
        {
          "reference": 3,
          "chunk_id": 114,
          "document_id": 9,
          "document_version": 2,
          "title": "Catalogue Atlas",
          "heading_path": "Admissions / Calendrier",
          "page_start": 2,
          "page_end": 3,
          "source_url": null
        }
      ]
    }
  }
}
```

| Autre réponse `201` | `assistant_message.content` | `grounding.sources` |
| --- | --- | --- |
| `insufficient_evidence` sans passage fiable | Les documents consultés ne permettent pas de répondre à cette question. | `[]` |
| `insufficient_evidence` avec désaccord | Le catalogue indique le 14 septembre [1], tandis que le règlement indique le 21 septembre [3]. Les documents ne permettent pas de confirmer la date. | Les objets `GroundedSource` des références 1 et 3, dans l’ordre cité. |
| `clarification_needed` | Vous parlez du programme Atlas ou du programme Boréal ? | `[]` |

| HTTP | Cas |
| --- | --- |
| 401, 403, 404, 410 | Contrôles Bearer, rôle, propriétaire et expiration existants. Le `410` concerne la session visiteur. |
| 409 | `CONVERSATION_CLOSED`, `CONVERSATION_CHANGED` ou `GROUNDED_SOURCES_CHANGED`. Les deux derniers autorisent un nouvel envoi après vérification de l’historique ou des sources. |
| 422 | Requête invalide, question vide, entrée trop longue ou entrée d’embedding invalide. |
| 502, 503, 504 | Erreurs SA-53/54 des services d’embeddings ou de génération. `503 GROUNDED_ANSWER_BUSY` signale que les créneaux d’inférence du processus sont occupés. |

Toutes les erreurs utilisent l’enveloppe `error` et l’en-tête `X-Request-ID` de SA-5. Le [contrat OpenAPI](../Sprint%201/SA-5_OpenAPI.yaml) précise les schémas.

## Persistance et concurrence

Depuis SA-63, le backend vérifie que la connexion empruntée pour l’inférence est hors transaction. Les appels catalogue s’exécutent chacun dans une transaction courte. La réponse candidat peut contenir les métadonnées facultatives `protected_action` d’une confirmation ; les échanges de confirmation sont atomiques et ces messages sont exclus du contexte modèle. Les citations et l’enveloppe visiteur SA-55 restent compatibles. Voir [SA-63](sa63-agent-security.md).

SA-76 ajoute sur la réponse candidate en direct `guided_step`, une indication typée et vérifiée qui ouvre le formulaire sécurisé approprié. Cette indication n'est pas un reçu et n'est pas conservée après rechargement. Les confirmations et reçus `protected_action`, eux, restent persistés. Voir [SA-76](sa76-agent-guided-actions.md).

La révision SQL-first `0016_grounded_message_metadata` ajoute `conversation_message.grounding JSONB` sur `0015_document_indexing`. La colonne est nullable. PostgreSQL vérifie que seuls les messages assistant reçoivent un objet avec un statut reconnu et un tableau de sources. La révision ne remplit aucune ancienne ligne. Un retour de révision supprimerait les métadonnées SA-55 et conserverait le texte des messages. Déployer le schéma avant le backend SA-55 et coordonner ce déploiement avec le frontend qui lit le nouveau contrat candidat.

Le serveur lit l’historique et mémorise le dernier message dans une première transaction courte. SA-54 emprunte ensuite une connexion pendant l’inférence. Seule la recherche vectorielle ouvre sa propre transaction. Le pool réserve au moins une de ses cinq connexions aux opérations hors inférence en limitant les générations simultanées à quatre par processus.

Avant l’écriture, le serveur revalide le Bearer et le propriétaire, verrouille brièvement la conversation et compare le dernier message. Les documents cités doivent encore être publiés, non archivés et à la version citée. Les passages cités doivent toujours correspondre à ces versions. Le message utilisateur, la réponse et les métadonnées sont alors insérés dans une seule transaction.

Les citations enregistrées sont des instantanés, y compris après transfert SA-29 ou réindexation. La restauration de l’historique vérifie la disponibilité des URL publiques indépendamment de l’index vectoriel. Un retrait, un archivage, une suppression, une nouvelle version ou une modification d’URL masque le lien et conserve le numéro, le titre, la section et les pages historiques. Les fichiers privés restent accessibles via la route administrateur SA-42 selon ses propres droits.

## Vérification locale

- Exécuter les suites backend hors base avec les fichiers dotenv désactivés et les variables d’intégration PostgreSQL et Ollama absentes. Les tests de conversation remplacent `answer_question` par des résultats Pydantic déterministes. Les tests SA-54 valident séparément le format du fournisseur, les citations et la résolution de suivi avec Ollama simulé.
- Depuis la racine, exécuter `uv run --no-project --with-requirements database/requirements.txt --with pytest pytest -q database/tests` pour les tests SQL sans accès à une base. Le test hors connexion génère le SQL de `0015` vers `0016`. Les tests avec migration réelle restent désactivés sans autorisation et configuration locale explicites.
- Dans `frontend/`, exécuter `npm run typecheck`, `npm run lint` et `npm run build`. Avec l’API simulée dans le navigateur, vérifier l’envoi et le rechargement visiteur, l’association après consentement, la reprise candidat, les liens historiques inactifs et le brouillon conservé après un conflit.

Exemple pour lancer la suite backend depuis `backend/` dans PowerShell en ignorant dotenv et les cibles de test héritées.

```powershell
@'
import os
from unittest.mock import patch

for name in (
    "DATABASE_URL", "DOCUMENTS_TEST_DATABASE_URL", "RUN_SA53_E2E",
    "SMARTCAMPUS_RUN_LOCAL_MIGRATION_TESTS", "SMARTCAMPUS_LOCAL_MIGRATION_URL",
):
    os.environ.pop(name, None)

from app.core.config import Settings
Settings.model_config["env_file"] = None

import pytest
with patch("psycopg.connect", side_effect=AssertionError("Database connections disabled")):
    raise SystemExit(pytest.main(["-q", "-rs"]))
'@ | uv run --locked python -
```

## Vérification PostgreSQL et Ollama confiée à Khaled

### Résultats rapportés le 11 décembre 2026

Khaled a indiqué avoir terminé la vérification d’intégration avec PostgreSQL et Ollama réels.

- Les vérifications de l’API et du navigateur ont réussi pour les parcours visiteur et candidat.
- Le transfert de conversation avec consentement a réussi.
- Les vérifications de persistance des citations et de rollback ont réussi.
- La migration `0016_grounded_message_metadata` a été appliquée à la base de test Neon isolée. La base Neon par défaut n’a subi aucune modification.

### Procédure de vérification

1. Après autorisation d’exécuter des migrations, utiliser une base PostgreSQL jetable avec pgvector et le service Ollama configuré dans l’environnement de test de Khaled. Pour les tests de migration de ce dépôt, utiliser les garde-fous existants `SMARTCAMPUS_RUN_LOCAL_MIGRATION_TESTS=1` et `SMARTCAMPUS_LOCAL_MIGRATION_URL` avec une cible locale jetable. Exécuter notamment `database/tests/test_grounded_message_metadata_migration.py`. Utiliser une configuration isolée pour le serveur de test complet.
2. Publier et indexer un document fictif avec un programme unique, une date explicite et une section identifiable. Depuis `/chat`, poser une question dont la réponse figure dans le document, puis une question sur une donnée absente. Vérifier dans Swagger et le navigateur le `201`, les références et la réponse avec preuve insuffisante. Poser ensuite une question de suivi ambiguë et vérifier la demande de clarification.
3. Recharger le chat, transférer avec consentement, vérifier que l’ancien accès visiteur est refusé, puis poursuivre depuis l’espace candidat. Vérifier la correspondance des numéros, la restitution des deux messages et la persistance de l’historique au rechargement.
4. Réindexer le document à version identique et vérifier que les citations sauvegardées restent affichées. Retirer le document ou publier une nouvelle version et vérifier la disparition du lien historique. Pendant une réponse en cours, provoquer un changement de source ou un envoi concurrent et vérifier que la requête devenue obsolète ne crée aucun message.
5. Provoquer une indisponibilité du fournisseur dans l’environnement isolé. Vérifier le code d’erreur et l’absence d’échange partiel dans PostgreSQL. Joindre les résultats des deux parcours, les statuts et les identifiants de requête utiles au compte rendu.
