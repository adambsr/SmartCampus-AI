# SA-41 · SA-42 · Documents officiels

L'administrateur importe les documents officiels de l'IIT et de l'ISB (PDF ou DOCX), modifie leurs informations, publie une nouvelle version, publie ou retire un document. Seuls les documents publiés pourront alimenter la base vectorielle (SA-46 à SA-50). Toutes les routes exigent un compte `admin` : un candidat, un responsable entretiens ou un jeton visiteur reçoit 401 ou 403.

## Données (SA-42, révision `0011_document_management`)

La révision additive succède à `0010_appointment_booking` et réutilise la table `source_document` de SA-14.

- `publication_status` (`draft`, `published`, `withdrawn`) est l'état éditorial. Il reste distinct de `status` (`active`, `needs_ocr`, `archived`), qui décrit l'état du crawler et de l'extraction.
- `created_by`, `updated_by`, `published_at`, `published_by`, `withdrawn_at` et `withdrawn_by` tracent les actions de l'administrateur. Des contraintes imposent une date de publication pour un document publié et une date de retrait pour un document retiré.
- `source_url` devient facultative, car un fichier importé n'a pas d'URL publique. Elle reste unique pour les pages crawlées.
- `document_format` accepte la nouvelle valeur `docx`.
- La nouvelle table `source_document_file` garde une ligne par version de fichier : nom d'origine, type MIME, taille, SHA-256, auteur et date. La paire `(document_id, version)` est unique.
- Reprise des données : les documents existants viennent des sites officiels. Ceux au statut `active` passent à `published` (date de publication = date de crawl), ceux au statut `archived` passent à `withdrawn`. Aucune ligne n'est supprimée.

Les fichiers sont rangés hors de git dans `DOCUMENT_STORAGE_DIR` (par défaut `backend/storage/documents`, ignoré par `.gitignore`), sous la clé `<document_id>/v<version>.<extension>`. La base ne garde que cette clé. Le backend vérifie l'extension, la signature du contenu (`%PDF-` ou archive Word contenant `word/document.xml`) et la taille (`DOCUMENT_MAX_UPLOAD_MB`, 10 Mo par défaut, comme le contrat SA-5).

## API (SA-41)

Les sept opérations sont décrites dans le [contrat SA-5](../Sprint%201/SA-5_OpenAPI.yaml), sous l'étiquette « Documents officiels ».

| Méthode et chemin | Rôle |
|---|---|
| `GET /api/v1/admin/documents` | Lister avec filtres `publication_status`, `institution`, `document_type`, `program_code`, `q`, `limit`, `offset` |
| `POST /api/v1/admin/documents` | Importer un fichier (multipart) : création en version 1 au statut `draft` |
| `GET /api/v1/admin/documents/{id}` | Détail et historique des versions |
| `PATCH /api/v1/admin/documents/{id}` | Modifier titre, catégorie, formation, langue ou année universitaire |
| `POST /api/v1/admin/documents/{id}/versions` | Nouvelle version du fichier |
| `POST /api/v1/admin/documents/{id}/publish` | Publier |
| `POST /api/v1/admin/documents/{id}/withdraw` | Retirer |
| `GET /api/v1/admin/documents/{id}/file?version=` | Télécharger la version courante ou une version précédente |

## Règles

- La formation liée doit appartenir au même établissement que le document.
- Une nouvelle version garde le statut de publication. Elle efface le texte extrait de la version précédente pour qu'il soit extrait à nouveau (SA-44, SA-49). Un fichier identique à la version courante est refusé (409 `DOCUMENT_UNCHANGED`), tout comme une version pour un document retiré (409 `DOCUMENT_WITHDRAWN`).
- Retirer un document ne le supprime pas : l'historique reste disponible et SA-48 à SA-50 retireront ses passages de la base vectorielle. Il peut être publié à nouveau.
- Publier exige un fichier ou un contenu extrait. Publier deux fois ou retirer deux fois renvoie un conflit 409.
- Le fichier est écrit sur le disque avant l'insertion de sa ligne. En cas d'erreur, le fichier est effacé et la transaction annulée.

## Écart avec le contrat SA-5

Le contrat SA-5 prévoyait des routes futures `/documents` communes aux fichiers des candidats et au corpus officiel (catégories `candidate_file` et `official_corpus`, identifiants UUID, suppression définitive). Le corpus officiel a ses propres routes `/admin/documents`, avec des identifiants entiers (table `source_document`) et un retrait au lieu d'une suppression, pour garder l'historique demandé par SA-48. Les routes `/documents` restent marquées `future` pour les fichiers des candidats (SA-70). Le Sprint 2 demande aussi de garder les pièces d'équivalence hors du corpus RAG public. Cet écart est à valider par l'équipe.

## Tests

- `backend/tests/test_admin_documents.py` (base factice) : accès réservé à l'administrateur sur les huit routes, validation des champs, PATCH vide ou inconnu, stockage des fichiers PDF et DOCX, refus des faux fichiers, fichiers vides et trop gros, clés hors du dossier de stockage.
- `backend/tests/test_admin_documents_db.py` (PostgreSQL local jetable, opt-in) : cycle complet import, modification, publication, nouvelle version DOCX, téléchargement, retrait et republication ; filtres et pagination ; références invalides et documents inconnus. Il faut définir `DOCUMENTS_TEST_DATABASE_URL` vers une base locale migrée à `head`. Le test refuse une URL Neon.

## Déploiement

Appliquer la révision `0011_document_management` avant de démarrer ce backend. Elle ajoute des colonnes avec valeur par défaut et une table vide ; la mise à jour des documents existants ne touche que `source_document`.
