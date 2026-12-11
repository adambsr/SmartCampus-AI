# SA-46 — Stockage vectoriel des passages (pgvector)

## Objectif

Stocker les passages (chunks) des documents officiels avec leur embedding,
et retrouver les passages les plus proches d'une question, uniquement dans
les documents **publiés** et dans leur **version courante**.

## Décisions reprises de SA-45 (KC)

- Modèle : `qwen3-embedding:0.6b` (Ollama), le même pour les passages et les questions.
- Vecteurs de **1024 dimensions**, distance **cosinus**.
- Métadonnées par passage : `chunk_index`, id + version du document,
  `heading_path`, pages, `token_count`.

## Migration `0013_vector_store` (non appliquée sur Neon)

Fichier SQL : `database/schema/vector_store_schema.sql`.

1. Ajoute `document_chunk.document_version` (remplie avec la version actuelle du
   document pour les lignes existantes, puis `NOT NULL`, `>= 1`).
2. Remplace l'unicité `(document_id, chunk_index)` par
   `(document_id, document_version, chunk_index)`.
3. Vide les embeddings existants qui n'ont pas 1024 dimensions, puis fixe le type
   `embedding vector(1024)`.
4. Contrainte : un passage avec embedding doit avoir `embedding_model`.
5. Index HNSW `vector_cosine_ops` sur `embedding`.

Le downgrade revient à l'état 0012 (il supprime les passages des anciennes versions).

La migration suit `0012_equivalence_dossier` (SA-70). Elle n'est pas appliquée sur Neon :
Adam s'occupe de l'approbation finale et du déploiement.

## Service `app/services/vector_store.py`

### `store_document_chunks(conn, *, document_id, document_version, chunks, embedding_model) -> int`

- `chunks` : liste de `ChunkToStore` (`chunk_index`, `content`, `heading_path`,
  `token_count`, `embedding`, `metadata`).
- Chaque vecteur est vérifié à la création du `ChunkToStore` (erreur de validation Pydantic) : 1024 valeurs, finies, pas toutes à zéro.
- Dans une transaction : verrouille le document, refuse une version qui n'est pas
  la version courante, supprime les passages de cette version, puis insère les nouveaux.
- **Idempotent** : relancer l'indexation remplace les passages, sans doublons.

Erreurs (`AppError`) :

| Code | HTTP | Cas |
|---|---|---|
| `INVALID_CHUNKS` | 422 | `chunk_index` en double, modèle vide |
| `DOCUMENT_NOT_FOUND` | 404 | document inconnu |
| `STALE_DOCUMENT_VERSION` | 409 | version différente de la version courante |

### `search_chunks(conn, query_embedding, *, limit=5, institution=None, program_code=None, document_types=None, min_similarity=None, embedding_model=None)`

- Ne renvoie que les passages de documents `published`, non archivés, version courante,
  avec embedding.
- Filtres optionnels : établissement (`IIT`, `ISB`), code programme, types de document.
- SA-53 filtre aussi par `embedding_model` pour comparer les vecteurs du même modèle.
- Tri par distance cosinus ; `similarity = 1 - distance`.
- `limit` entre 1 et 50 (`INVALID_SEARCH_LIMIT`), vecteur de requête invalide → `INVALID_QUERY_EMBEDDING`.
- `hnsw.ef_search` est augmenté localement (au moins 40, `limit × 8`) pour garder
  de bons résultats avec les filtres.

Chaque résultat contient le texte du passage, `heading_path`, les métadonnées,
`document_id`, `document_version`, titre, type, établissement, programme et `similarity`,
ce qui permet de remplir `sources[]` dans les réponses (SA-55 / SA-72).

## Compatibilité avec SA-45 (code réel de KC)

- `Settings.embedding_dimensions` (1024 par défaut) et `Settings.embedding_model`
  (`qwen3-embedding:0.6b`) correspondent à la colonne `vector(1024)`. Un test le vérifie.
- `chunks_with_embeddings(chunks, embeddings, *, document_id, document_version)` associe
  les `Chunk` de `chunk_document` aux vecteurs de `embed()`, dans le même ordre. Il refuse
  un nombre différent de vecteurs, ou des passages d'un autre document ou d'une autre
  version (`INVALID_CHUNKS`).

```python
chunks = chunk_document(extracted, document_id=doc_id, version=version)   # SA-45
vectors = embed([c.content for c in chunks])                               # SA-45
store_document_chunks(conn, document_id=doc_id, document_version=version,
                      chunks=chunks_with_embeddings(chunks, vectors, document_id=doc_id,
                                                    document_version=version),
                      embedding_model=settings.embedding_model)
```

## Tests

- `backend/tests/test_vector_store.py` : tests sans base (validation) et tests avec base
  (publication, remplacement, versions refusées, taille du vecteur, index HNSW).
- Les tests avec base ne tournent que si `DOCUMENTS_TEST_DATABASE_URL` est défini,
  et refusent une URL Neon (règle AGENTS.md). Testés sur une base PostgreSQL 16 + pgvector locale :
  migration upgrade/downgrade/upgrade OK, 11 tests OK.
- Test de bout en bout : sortie réelle de `chunk_document` → stockage → recherche
  (`test_sa45_pipeline_output_is_stored_and_found`).
- `database/tests/test_vector_store_migration.py` (même principe que les tests de migration
  d'Adam) : passage de 0012 à 0013 avec des passages existants (version remplie, vecteurs de
  768 dimensions vidés, index HNSW, taille et modèle imposés).
