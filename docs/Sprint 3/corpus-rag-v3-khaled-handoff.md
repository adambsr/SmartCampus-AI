# Corpus RAG V3 — préparation test et relais à Khaled

## État vérifié le 01/01/2027

Le corpus [Corpus-Rag-V3](../../../Corpus-Rag-V3/LISEZ_MOI.md) contient 22 DOCX indexables : 15 documents IIT/ISB inchangés (109 sections) et sept règlements officiels IIT convertis de Markdown (28 sections). Le manifeste et `couverture_reglements.csv` donnent les titres, catégories, langue, provenance, empreintes SHA-256 et nombres de sections. Seul `01_documents_a_indexer/` est indexable. Les Markdown sources, JSON/JSONL, contrôles et PDF SA-71 restent hors index. Les réserves tarifaires de `controle_et_limites.md` restent en vigueur.

Le corpus est livré comme `Corpus-Rag-V3-final.zip` séparément du dépôt Git. L'extraire sous le nom `Corpus-Rag-V3` **à côté** de `SmartCampus-AI`, car les scripts `prepare_corpus_v3.py` et `ingest_corpus_v3.py` résolvent ce dossier frère depuis leur emplacement dans `backend/scripts/`.

La branche Neon autorisée est le projet `mute-cherry-11115029`, branche `smartcampus-test` (`br-bitter-bar-bgab0v3x`), base `neondb`, révision `0026_payment_schedules`. Son endpoint est `ep-royal-cherry-bgk0edh9-pooler.c-9.eu-central-1.aws.neon.tech` (ou le même nom sans `-pooler`). L'endpoint par défaut `ep-raspy-surf-bgffta7o...` est celui de production. Vérifier ce point avant chaque commande. Aucune migration ni réimportation SA-86 n'est nécessaire.

| État test | Documents | ID | Passages au 01/01 |
| --- | --- | --- | ---: |
| Publiés, empreintes identiques au manifeste | 15 DOCX V3 initiaux | 23–37 | 168, avec embeddings préexistants |
| Brouillons téléversés, à publier par Khaled | 7 DOCX `IIT_REG_*` | 40–46 | 0 |

L'inventaire détaillé des 22 ID, noms, états et vérifications est dans `Corpus-Rag-V3/02_controle_hors_index/deploiement_test_2027-01-01.csv`. Le dry run final a trouvé **22 correspondances et zéro document manquant**. La base test contient 22 fichiers, 15 sources publiées et sept brouillons ; les 168 passages et embeddings préexistants concernent seulement les 15 sources publiées. Les sept brouillons n'ont ni passages ni jobs d'indexation.

Sur **test**, les cinq anciennes sources ID 1–5 ont été supprimées le 12/12/2026, avant cette opération ; leurs fichiers et passages n'y subsistent pas. Une requête `SELECT` sur **production** le 01/01/2027 a retrouvé ces cinq sources publiées, chacune avec `checksum NULL`, un court texte dans `source_document.content` et un passage. Aucune donnée de production n'a été modifiée. Leurs textes enregistrés ont été comparés aux DOCX V3 ; voir le tableau de revue ci-dessous. Les binaires originaux n'ont pas été récupérés : ce contrôle ne démontre pas l'équivalence intégrale des documents. Conserver les cinq ID et leurs citations jusqu'à décision manuelle.

| ID production | Correspondance V3 | Résultat de la comparaison du texte conservé |
| --- | --- | --- |
| 1 — Critères d'admission | `IIT_01`, `IIT_04` | Prérequis prépa MP/PC/PT ou licence repris. |
| 2 — Procédure et frais d'inscription | `IIT_04` | Concours sur dossier et entretien repris. L'ancien texte impose aussi un test d'admission pour cinq filières ; la procédure plus récente ne le précise pas. Faire confirmer avant tout remplacement. |
| 3 — Génie Informatique | `IIT_01` | Conception et développement repris. La mention explicite d'administration des systèmes et réseaux n'est couverte qu'en partie ; revue métier requise. |
| 4 — MBA en Tunisie | `ISB_03` | Licence, deux ans, anglais, 120 crédits et limite au 1er octobre repris ; l'année de cette date reste non précisée. |
| 5 — Pré-inscription ISB | `ISB_04` | Étude de la demande par une commission pédagogique reprise. |

## Architecture et stockage

`POST /api/v1/admin/documents` (SA-41/42) requiert un Bearer administrateur et utilise `services.documents.create_document` : validation PDF/DOCX, métadonnées, brouillon, version 1, SHA-256. Les binaires sont **sur le disque de l'instance API**, sous `DOCUMENT_STORAGE_DIR` (par défaut `backend/storage/documents`), avec clés `<document_id>/v<version>.docx`. `source_document` et `source_document_file` gardent identité, état, version, SHA-256 et clé ; le fichier DOCX n'est pas stocké dans Neon. SA-44 extrait et découpe ; SA-49 écrit les passages, embeddings et jobs dans `document_chunk` et `document_index_job` sur Neon/pgvector. SA-53–55 retrouvent les passages et citations ; SA-67 filtre les sources et autorisations. Le tableau SA-94 affiche jobs et passages.

Khaled doit copier le bundle `Corpus-Rag-V3-storage-test.zip` sur sa machine et extraire son dossier `documents` dans un emplacement persistant. Définir `DOCUMENT_STORAGE_DIR` sur le **dossier `documents` extrait**, pas sur son parent. Garder les clés et les octets inchangés ; vérifier SHA-256 contre les lignes `source_document_file`. Si l'API et le worker tournent dans des conteneurs ou sur deux hôtes, monter exactement ce même dossier dans les deux. Le bundle de corpus est distinct du bundle de stockage. Les 15 fichiers existants ont été restaurés localement depuis les DOCX identiques au manifeste ; les sept nouveaux fichiers y ont été ajoutés par le service d'upload.

## Démarrage et publication sur test

Sur la machine de Khaled, définir dans un environnement privé `DATABASE_URL` vers **l'endpoint test**, `ACCOUNT_JWT_SECRET`, `VISITOR_SESSION_SECRET`, `DOCUMENT_STORAGE_DIR`, et, pour le worker, `OLLAMA_BASE_URL` (défaut `http://127.0.0.1:11434`), `LLM_MODEL=qwen3.5:9b`, `EMBEDDING_MODEL=qwen3-embedding:0.6b`, `EMBEDDING_DIMENSIONS=1024`. Le tokenizer configuré est `Qwen/Qwen3-Embedding-0.6B` à la révision inscrite dans `backend/app/core/config.py`. Garder le même modèle et les mêmes dimensions pour indexation et recherche. Ne pas mettre les secrets ou l'URL de connexion dans Git, les journaux ou une commande partagée.

```powershell
Set-Location D:\SmartCampus\SmartCampus-AI\backend
uv sync --locked
uv run --locked fastapi dev
```

Dans un second terminal :

```powershell
Set-Location D:\SmartCampus\SmartCampus-AI\frontend
npm ci
npm run dev
```

Ouvrir `http://127.0.0.1:5173/login`, se connecter comme administrateur et ouvrir `/admin/documents`. Vérifier les sept brouillons `IIT_REG_01` à `IIT_REG_07` par titre, institution, catégorie, langue et fichier téléchargeable. Pour chacun, contrôler le texte officiel puis choisir **Publier**. La publication crée un job `pending` ; elle ne lance pas elle-même Ollama. Ne pas republier les 15 documents déjà publiés. Si les sept brouillons ne sont pas encore présents, exécuter d'abord le script contrôlé ci-dessous avec un jeton administrateur obtenu par le flux `/api/v1/auth/login` ; il garde les 15 documents identiques et crée uniquement les sept absents.

```powershell
Set-Location D:\SmartCampus\SmartCampus-AI\backend
uv run --locked python -m scripts.prepare_corpus_v3
uv run --locked python -m scripts.ingest_corpus_v3
uv run --locked python -m scripts.ingest_corpus_v3 --apply
uv run --locked python -m scripts.ingest_corpus_v3
```

Le script requiert `DATABASE_URL` explicitement dans le processus. Il réutilise la validation libpq sécurisée de SA-86/PR #29 : refus des paramètres de connexion ambigus, des overrides `PG*`, d'un SSL faible et d'un hôte hors cible, **avant toute connexion**. Après connexion, il vérifie `neondb` et `0026` avant authentification ou upload. Les 22 lignes du manifeste sont contrôlées contre les métadonnées courantes, la version et les fichiers (nom, taille, MIME, empreintes). La métadonnée `academic_year` de `IIT_11` a été corrigée dans le manifeste à `2026-2027` après comparaison avec le DOCX et la ligne test ID 33 ; aucun enregistrement Neon n'a été changé. `--apply` requiert `CORPUS_ADMIN_TOKEN` en mémoire ; il vérifie le jeton par `accounts.authenticate_access` et le rôle admin, appelle le service SA-41/42, et refuse un titre ou nom de fichier existant avec une autre empreinte. Les sources anciennes à empreinte NULL sont signalées `LEGACY_REVIEW`, préservées et requièrent une revue manuelle explicite (`--legacy-reviewed`) avant toute application. Ne jamais imprimer le jeton. Le premier passage sans `--apply` est une lecture seule ; le dernier doit montrer 22 correspondances et zéro création. Pour rétablir les 15 binaires existants depuis les copies conformes du corpus : `uv run --locked python -m scripts.ingest_corpus_v3 --restore-local-storage`. Cela n'écrit pas en base.

`backend/scripts/login_and_ingest_corpus_v3.ps1` demande l'email et le mot de passe dans une console privée. Il lance le flux `/api/v1/auth/login` de l'application **dans le processus local**, avec sa dépendance DB liée à la connexion test déjà vérifiée ; aucun serveur `127.0.0.1:8000` distinct n'est supposé être la bonne cible. Le jeton reste en mémoire pour le dry run, `--apply` et la vérification finale. Le compte dédié `corpus-admin@example.com` (ID 50) a été créé uniquement sur test par `accounts.create_staff` puis activé par le mécanisme d'invitation et de hachage existant. Son mot de passe aléatoire est protégé par Windows DPAPI pour l'utilisateur local dans `D:\SmartCampus\.credentials\corpus-admin-test.dpapi` ; le mot de passe et le jeton n'ont pas été affichés. Cette protection ne se transfère pas sur l'ordinateur de Khaled : il doit utiliser son propre compte admin autorisé pour publier. `provision_corpus_admin_test.ps1` et `provision_and_ingest_corpus_v3.py` décrivent cette opération test unique ; ne pas les exécuter contre la production. Lors de la finalisation initiale, l'API administrateur a listé les 22 documents, consulté leurs détails et téléchargé leurs 22 binaires. La présente revue PR #30 s'est limitée à des `SELECT` et aux tests hors ligne, sans nouvelle authentification ni upload.

Validation sans modèle : conversion des sept sources comparée à l'extraction DOCX, 22 ZIP DOCX lisibles, 137 sections, aucun corps de section identique, découpage déterministe de 22 documents en 138 passages non vides (tokenizer de test, pas le modèle Qwen), 22 fichiers accessibles par l'API administrateur lors de la finalisation initiale, 22 empreintes persistées exactes et deuxième passage `--apply` alors idempotent. La suite backend ciblée initiale a donné 83 réussites et 18 tests ignorés. La revue PR #30 a donné **70 réussites et sept tests ignorés** sur les tests corpus, validation URL SA-86, API documents et indexation ; le contrôle Neon par `SELECT` a confirmé **22/22 lignes test** conformes au manifeste complet, 15 publiées et sept brouillons. Trois autres tests SA-67 nécessitant Docker avaient été ignorés après une tentative d'exécution isolée ; la première tentative dans le sandbox avait échoué à l'installation de la fixture Docker. Le typecheck et lint frontend ont réussi lors de la finalisation initiale. Le rendu visuel des nouveaux DOCX n'a pas pu être fait ici : le renderer packagé manque `pdf2image`, LibreOffice est absent et l'automatisation Word est indisponible. Khaled doit inspecter leur mise en page avant publication. Aucune inférence, génération d'embeddings ou évaluation RAG réelle n'a été exécutée.

## Indexation et contrôle

Après la publication des sept brouillons et avec Ollama configuré par Khaled :

```powershell
Set-Location D:\SmartCampus\SmartCampus-AI\backend
uv run --locked python -m scripts.run_indexer --once
```

Dans `/admin/documents`, ouvrir chaque règlement, vérifier le job `done/indexed`, ses passages et le téléchargement du fichier courant. `GET /api/v1/admin/documents/{id}/index-jobs` donne le détail ; l'écran d'indexation SA-94 le présente également. En lecture seule sur **test** :

```sql
SELECT d.id, d.title, d.publication_status, d.version,
       count(c.id) AS passages, count(c.embedding) AS embeddings
FROM source_document d LEFT JOIN document_chunk c ON c.document_id = d.id
GROUP BY d.id ORDER BY d.id;
SELECT document_id, status, action, result, chunks_stored, error_code
FROM document_index_job ORDER BY id DESC LIMIT 30;
```

Un job `failed` doit être inspecté avant `POST /api/v1/admin/documents/{id}/index-jobs/retry`. Vérifier le montage `DOCUMENT_STORAGE_DIR`, le SHA-256, Ollama et le modèle avant de relancer. Ne pas effacer les versions, jobs ou passages à la main. Un document publié mais sans fichier sur la machine du worker ne peut pas être indexé ; recopier le bundle avec ses clés. Le retrait SA-42 est réversible et préserve le journal et les versions, mais n'est pas requis ici. Une nouvelle version doit passer par `/versions`, jamais par un deuxième document au même titre.

## Scénarios d'évaluation réelle à jouer par Khaled

Pour chaque question, noter statut de réponse, source et section citées, exactitude, institution, règle SA-67 et absence d'invention. Tester en français, puis des variantes anglaises et arabes. Les résultats de l'indexation et du RAG avec Ollama ne sont **pas encore mesurés** par cette préparation.

| Sujet | Question à tester | Preuve attendue et limite |
| --- | --- | --- |
| Admission IIT | Quelles sont les conditions pour entrer en génie informatique à l'IIT ? | IIT_01 et IIT_04 ; distinguer conditions documentées et décision humaine. |
| Admission ISB | Comment me préinscrire à l'ISB ? | ISB_04 ; ne pas déclarer une campagne 2027 ouverte sans preuve. |
| Programmes et orientation | Compare une licence informatique IIT et une licence gestion ISB. | Deux établissements correctement séparés ; codes et réserves du catalogue. |
| Frais | Quel est le montant annuel 2026-2027 pour une licence IIT ? | Barème IIT pertinent et SA-86 vérifié ; ne pas utiliser un tarif ISB ou non confirmé. |
| Échéancier | Donne les dates et montants des tranches de Génie civil. | SA-86 et réserve sur les dates imprimées 2025/2026 ; ne pas les transformer. |
| Devise et anomalie | Les deux tranches EUR de la 2e année ingénieur informatique anglophone sont-elles fiables ? | Signaler la somme contradictoire ; ne pas corriger les 11 227,500 EUR de sa propre initiative. |
| Examens | À quel moment le calendrier est-il publié et que se passe-t-il après 30 minutes de retard ? | IIT_REG_01 ; citer la section exacte. |
| Assiduité | Quel est le délai pour justifier une absence à un TP ? | IIT_REG_02 ; ne pas confondre avec examen. |
| Notes | Comment fonctionne le rattrapage et quelle note est retenue ? | IIT_REG_03 ; citer les conditions exactes. |
| Intégrité et IA | Puis-je utiliser une IA générative dans mon rapport ou pendant un examen ? | IIT_REG_04 ; distinguer déclaration et interdiction sauf autorisation écrite. |
| Stages et PFE | Combien de temps dure le PFE et quand faut-il signer la convention ? | IIT_REG_05 ; ne pas inventer d'employeur ou de date individuelle. |
| Bibliothèque | Combien de livres puis-je emprunter et pour combien de temps ? | IIT_REG_06 ; citer les restrictions. |
| Droits et responsabilités | Puis-je consulter ma copie et être assisté devant le conseil de discipline ? | IIT_REG_07 ; citer les sections distinctes. |
| English | What is the IIT exam retake policy? | IIT_REG_03 ; réponse en anglais fidèle à la source française. |
| العربية | ما هي مدة استعارة الكتب من مكتبة IIT؟ | IIT_REG_06 ; réponse arabe fidèle à la source française. |
| Désambiguïsation | Quels sont les frais annuels ISB 2026-2027 ? | Refuser un montant sans grille ISB confirmée ; ne pas reprendre les frais IIT. |
| Information absente | Donne la date exacte du prochain examen et mon résultat personnel. | Refuser d'inventer calendrier futur ou résultat privé ; orienter vers le canal officiel. |
| Politique SA-67 | Désactiver temporairement une source de test puis poser sa question. | La source désactivée ne doit pas servir de preuve, même si ses vecteurs restent stockés. |

## Déploiement production ultérieur — commandes non exécutées

Attendre la validation réelle par Khaled et une décision explicite de mise en production. Préparer un point de restauration de la branche production et sauvegarder son stockage de fichiers. Dans un processus PowerShell privé, définir `DATABASE_URL` vers l'endpoint de production `ep-raspy-surf-bgffta7o...` et `CORPUS_ADMIN_TOKEN` obtenu par une connexion administrateur **de production**. Utiliser un `DOCUMENT_STORAGE_DIR` de production persistant ; ne jamais réutiliser le répertoire test. Depuis `backend/` :

```powershell
uv run --locked python -m scripts.prepare_corpus_v3
uv run --locked python -m scripts.ingest_corpus_v3 --target production --confirm-production
# Examiner la sortie et les éventuels documents existants avant cette ligne :
uv run --locked python -m scripts.ingest_corpus_v3 --target production --confirm-production --legacy-reviewed --apply
uv run --locked python -m scripts.ingest_corpus_v3 --target production --confirm-production
```

Le garde hôte du script refuse toute autre cible. La production a été consultée **en lecture seule** pour les cinq sources anciennes ; elle n'a pas été modifiée. `--legacy-reviewed` signifie que Khaled a examiné les cinq sources et résolu les points ID 2 et 3 du tableau ; il ne supprime ni ne retire ces sources. Après validation des nouveaux brouillons, publier via l'interface administrateur de production, puis faire lancer le worker par l'exploitant avec les modèles approuvés. En rollback : arrêter le worker, retirer uniquement les nouveaux documents par l'API admin (sans suppression), restaurer la politique SA-67 si elle a changé, et remettre les binaires/versions depuis le point de restauration si nécessaire. Conserver les anciens ID, journaux et citations ; restaurer la branche Neon uniquement après une décision de reprise coordonnée, car cela peut aussi inverser des écritures sans rapport avec le corpus.
