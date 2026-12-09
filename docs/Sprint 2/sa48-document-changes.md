# SA-48 — Détection des changements des documents

## Objectif

Enregistrer automatiquement chaque ajout, modification ou suppression d'un document
officiel dans une table PostgreSQL dédiée, pour garder l'historique et permettre à la
synchronisation avec la base vectorielle (SA-49 / SA-50) de savoir quoi traiter.

## Choix : un trigger PostgreSQL

Le journal est rempli par un **trigger** sur `source_document`, pas par le code Python.
Ainsi, aucun changement n'est oublié, qu'il vienne de l'API admin (SA-41), d'un import
du crawler ou d'une requête SQL directe. Le journal est **en ajout seulement**
(on n'y modifie ni ne supprime rien) ; l'état des traitements (en attente, en cours,
terminé, échoué) sera géré par SA-49.

## Migration `0014_document_changes` (non appliquée sur Neon)

Fichier SQL : `database/schema/document_changes_schema.sql`. Elle suit `0013_vector_store` (SA-46).

Table `document_change` :

| Colonne | Rôle |
|---|---|
| `document_id`, `external_id`, `title` | Document concerné (pas de clé étrangère : l'historique reste après suppression) |
| `change_type` | `created`, `updated`, `new_version`, `published`, `withdrawn`, `archived`, `deleted` |
| `document_version`, `previous_version` | Version après le changement et version d'avant |
| `publication_status`, `document_status` | État du document après le changement |
| `changed_fields` | Colonnes modifiées (ex. `{title}`, `{checksum,format,version}`) |
| `changed_by` | Administrateur auteur, si connu (sinon `NULL`) |
| `changed_at` | Date du changement |

Règles du trigger :

- Une seule ligne par modification. Si plusieurs choses changent ensemble, le type le plus
  important l'emporte : `archived` > `published` / `withdrawn` > `new_version` > `updated`.
- Les mises à jour purement techniques (`updated_at`, `updated_by`, `last_synced_at` seules,
  par exemple un passage du crawler sur un document inchangé) ne créent **aucune** ligne.
- Repasser un document en `draft` est noté `withdrawn` (il ne doit plus être utilisé par l'agent).
- Auteur : `published_by` pour une publication, `withdrawn_by` pour un retrait, sinon
  `updated_by` si `updated_at` a changé dans la même requête (c'est le cas pour l'API admin).
- À la migration, chaque document existant reçoit une ligne `created`.

## Ce que SA-49 / SA-50 en feront

| Changement | Action sur la base vectorielle |
|---|---|
| `published`, `new_version` d'un document publié | (Ré)extraire, découper, calculer les embeddings, `store_document_chunks` |
| `withdrawn`, `archived`, `deleted` | Retirer ses passages (la recherche les exclut déjà) |
| `updated` | En général rien (titre, langue...) ; réindexer si nécessaire |

## API

`GET /api/v1/admin/documents/{document_id}/changes` (administrateur) : historique du plus
récent au plus ancien, toujours disponible après suppression du document ; 404 si aucun historique.
Ajouté dans `docs/Sprint 1/SA-5_OpenAPI.yaml`.

## Tests

`backend/tests/test_document_changes_db.py` (base locale jetable, même garde anti-Neon que SA-41) :
cycle complet (création, modification, publication, nouvelle version, retrait), mises à jour
techniques ignorées, archivage et suppression conservés, 404 pour un document inconnu.
Migration testée en upgrade / downgrade / upgrade sur PostgreSQL 16 local.
