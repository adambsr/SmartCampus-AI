# SA-50 — Modifications, suppressions et erreurs

## Objectif

Mettre à jour les passages quand un document change, supprimer ceux d'un document retiré,
permettre la relance des traitements échoués, sans jamais créer de doublons.

## Ce qui était déjà couvert par SA-46 / SA-48 / SA-49

| Situation | Comportement |
|---|---|
| Nouvelle version, nouveau texte | Le job réindexe la version courante et supprime les passages des anciennes versions |
| Document retiré, archivé, supprimé | Le job supprime tous ses passages ; la recherche les exclut de toute façon |
| Même document modifié plusieurs fois | Les jobs en attente du document sont traités ensemble, une seule fois |
| Document modifié pendant le calcul | Stockage refusé (version périmée), job `superseded`, le job suivant s'en charge |
| Doublons | Impossibles : unicité `(document_id, document_version, chunk_index)` et remplacement de la version à chaque traitement |

## Ajouts de SA-50 (pas de nouvelle migration)

### Relance des échecs — `retry_failed`

Remet des jobs `failed` en `pending`. Un échec rendu inutile par un job plus récent du même
document déjà réussi (`done`) n'est **pas** relancé. Le nombre de tentatives (`attempts`)
continue d'augmenter, et l'erreur précédente est effacée quand le job repart.

- **Automatique** (worker) : à chaque tour, seulement les erreurs temporaires
  (`EMBEDDING_UNAVAILABLE`, `EMBEDDING_TIMEOUT`, `EMBEDDING_INVALID_RESPONSE`,
  `UNEXPECTED_ERROR`) et moins de `--max-attempts` tentatives (3 par défaut).
- **Manuelle** (administrateur) : `POST /api/v1/admin/documents/{document_id}/index-jobs/retry`
  relance tous les échecs du document, y compris un fichier illisible après correction.
  Réponse `{"document_id": …, "retried_job_ids": […]}` ; 409 `NO_FAILED_INDEX_JOB` s'il n'y a rien
  à relancer ; 404 si le document est inconnu.

### Jobs bloqués — `requeue_stale`

Si le worker s'arrête au milieu d'un traitement (plantage, PC éteint), le job reste `running`.
À chaque tour, le worker remet en file les jobs `running` depuis plus de `--stale-minutes`
(30 par défaut).

### Worker

```
uv run python -m scripts.run_indexer [--once] [--no-retry] [--max-attempts 3] [--stale-minutes 30]
```

## Tests

`backend/tests/test_document_indexing.py` (base locale jetable) :
- relance admin après une panne d'Ollama → indexé à la 2ᵉ tentative, aucun doublon si le même
  job repasse, 409 quand il n'y a plus rien à relancer, 404 pour un document inconnu ;
- relance automatique limitée aux erreurs temporaires et au nombre maximal de tentatives ;
- job bloqué en `running` remis en file puis traité ; échec rendu obsolète par un job plus récent non relancé.

Le worker a aussi été lancé (`--once`) sur la base locale : jobs bloqués remis en file, puis traités.
