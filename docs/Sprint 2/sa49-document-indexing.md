# SA-49 — Traitement et indexation automatiques

## Objectif

Mettre à jour la base vectorielle automatiquement, en arrière-plan, quand un document
officiel est ajouté, modifié ou supprimé : extraction (SA-44), découpage et embeddings
(SA-45), stockage (SA-46), avec le suivi de l'état de chaque traitement
(en attente, en cours, terminé, échoué).

## Fonctionnement

```
source_document ──trigger SA-48──▶ document_change ──trigger SA-49──▶ document_index_job
                                                                       │ (pending)
                                     scripts/run_indexer.py ◀──────────┘
                                     extraction → chunks → embed → store_document_chunks
```

1. Chaque changement utile du journal SA-48 crée un **job** (`document_index_job`) :
   - `index` : document publié (et non archivé) créé, publié, nouvelle version,
     ou texte (`content`) / statut modifié ;
   - `remove` : document retiré, archivé ou supprimé ;
   - rien pour un brouillon ou une simple modification de titre, de type, etc.
     (la recherche lit ces informations directement dans `source_document`).
2. Le **worker** prend le job en attente le plus ancien (`FOR UPDATE SKIP LOCKED`, donc
   plusieurs workers ne prennent jamais le même), ainsi que tous les autres jobs en attente
   du même document, et les traite **une seule fois**.
3. Il regarde le document **tel qu'il est maintenant** :
   - publié et non archivé → texte du fichier de la version courante (PDF/DOCX), ou le
     Markdown du crawler (`content`) pour les pages web ; puis passages + embeddings,
     enregistrés pour la version courante ; les passages des anciennes versions sont supprimés ;
   - sinon → tous ses passages sont supprimés.
4. Le job passe à `done` (`result` = `indexed`, `removed` ou `superseded`) ou à `failed`
   avec `error_code` et `error_message`.

Comme le traitement applique toujours l'état actuel, il est **idempotent** : le relancer,
ou traiter un ancien job après un plus récent, ne crée jamais de doublons. Si le document
change pendant le calcul des embeddings, le stockage est refusé (version périmée) et le
job finit en `superseded` : le job créé par ce nouveau changement s'en occupe.

### Erreurs enregistrées

| `error_code` | Cas |
|---|---|
| `NEEDS_OCR`, `UNREADABLE` | Fichier sans texte lisible (passages supprimés) |
| `NO_CONTENT`, `NO_PASSAGES` | Ni fichier ni texte, ou texte vide |
| `FILE_MISSING` | Fichier de la version courante introuvable dans le stockage |
| `EMBEDDING_UNAVAILABLE`, `EMBEDDING_TIMEOUT`, `EMBEDDING_INVALID_RESPONSE` | Problème Ollama (SA-45) |
| `UNEXPECTED_ERROR` | Autre erreur (le job ne reste jamais bloqué en `running`) |

La relance des jobs échoués et des jobs bloqués est décrite dans `sa50-modifications-erreurs.md` (SA-50).

## Migration `0015_document_indexing` (non appliquée sur Neon)

Fichier SQL : `database/schema/document_indexing_schema.sql`, après `0014_document_changes`.
Table `document_index_job`, type `index_job_status` (`pending`, `running`, `done`, `failed`)
et trigger sur `document_change`. À la migration, chaque document déjà publié reçoit un job
`index` : le premier passage du worker remplit la base vectorielle.

## Lancer le worker

Depuis `backend/` (utilise `DATABASE_URL`, `DOCUMENT_STORAGE_DIR` et les réglages Ollama de SA-45) :

```
uv run python -m scripts.run_indexer --once    # traite la file puis s'arrête
uv run python -m scripts.run_indexer           # tourne en continu (vérifie toutes les 10 s)
```

Il écrit dans la base : à lancer sur Neon seulement avec l'accord de l'équipe.

## API

`GET /api/v1/admin/documents/{document_id}/index-jobs?limit=20` (administrateur) : derniers
jobs du document (état, tentatives, résultat, erreur) et `indexed_passages`, le nombre de
passages actuellement dans la base vectorielle. Ajouté dans `docs/Sprint 1/SA-5_OpenAPI.yaml`.

## Pour KC (SA-53 / SA-54)

Une fois un document publié et le worker passé, ses passages sont dans `document_chunk`
et `search_chunks` (SA-46) les retrouve. Les tests montrent le trajet complet :
fichier DOCX réel → extraction SA-44 → `chunk_document` → embeddings → recherche.

## Tests

- `backend/tests/test_document_indexing.py` : Markdown du crawler (sans base) ; avec une base
  locale jetable : publication → indexation, nouvelle version → anciens passages supprimés,
  retrait → passages supprimés, jobs d'un même document traités une seule fois, fichier
  illisible et panne d'Ollama → `failed`, page web du crawler indexée puis supprimée.
  Les embeddings sont remplacés par une version locale ; l'extraction et le découpage sont les vrais.
- `database/tests/test_document_indexing_migration.py` : jobs créés à la migration et par le trigger.
