# Sprint 3 — intégration orientation et gestion

## Périmètre et contrats

Implémentation séquentielle SA-87, SA-93, SA-94, SA-96, SA-86 et SA-97 sur `feature/sprint3-management-integration`. Les documents historiques de backlog restent inchangés. Les nouvelles opérations sont décrites par le fragment `docs/Sprint 1/SA-5_Sprint3.json`, référencé depuis le contrat SA-5 maintenu. Régénération depuis `backend` : `python -m scripts.export_sprint3_openapi`.

## SA-87 — orientation

- Interface : `frontend/src/pages/CandidateOrientationPage.tsx`, navigation candidat et lien depuis le tableau de bord.
- API : `POST /api/v1/candidates/me/orientation` dans `backend/app/api/v1/endpoints/candidates.py`. Réutilise `RecommendArgs`, `ToolResult` et le moteur déterministe SA-66 ; applique le drapeau catalogue et la politique SA-67.
- Le formulaire ne modifie pas le profil enregistré. Aucune candidature n'est créée par une recommandation. Le niveau « autre » conserve la demande de précision existante.
- Vérification initiale : deux tests API d'autorisation/validation/politique ; typecheck et lint réussis. Le test navigateur couvre clarification, raisons et lien de préinscription.

## SA-93 — documents

`frontend/src/pages/AdminDocumentsPage.tsx` et le client `frontend/src/services/api/management.ts` utilisent les API SA-41/42 pour la liste filtrée/paginée, l'import PDF/DOCX, l'édition, les versions, téléchargements historiques et publication/retrait confirmés. Aucun nouveau stockage ni migration. Vérification : 20 tests API, dont le cycle documentaire réel sur PostgreSQL/pgvector jetable à `0024`, réussis ; deux scénarios navigateur cumulés réussis, typecheck et lint réussis.

## Recette IA réelle — Khaled

Activer les outils catalogue dans le déploiement pilote puis vérifier une conversation propriétaire avec niveau manquant, un bac Math intéressé par le logiciel, une filière incompatible et une source indisponible. Contrôler l'appel réel de `recommend_programs`, les raisons et sources retournées, puis désactiver l'outil via SA-67 et vérifier le refus. La passerelle doit accepter le champ `tools` ; l'ancienne passerelle Kaggle avait retourné HTTP 400 pour ce champ. Aucun modèle n'est installé par ce chantier.

## SA-94 — suivi vectoriel

Le résumé d’indexation est ajouté à `DocumentSummary` et calculé dans la requête des documents, sans requête HTTP par ligne. `DocumentIndexing.tsx` lit les jobs et changements SA-48/49, relance via SA-50 et actualise les traitements actifs toutes les cinq secondes. Aucun pourcentage artificiel. Les résultats `superseded`, `removed` et `indexed` restent distincts. 29 tests documentaires/indexation réussis sur PostgreSQL jetable avec vrais extraction/découpage et embeddings déterministes. La recette Ollama doit vérifier les embeddings réels, le retrieval de la nouvelle version et l’exclusion immédiate après retrait ou désactivation SA-67.

## SA-96 — catalogue académique

- Backend : `schemas/catalogue_admin.py`, `services/catalogue_admin.py`, `services/catalogue_visibility.py`, `api/v1/endpoints/admin_catalogue.py` sous `backend/app`.
- Interface : `AdminCataloguePage.tsx`, `ManagementForm.tsx`, `StudyPlanEditor.tsx`. Édition des formations, admission/parcours acceptés, spécialisations, passerelles, plans/matières, campagnes, règles de frais et tarifs historiques. Les codes et établissements des formations restent stables.
- Migration additive `0025_catalogue_management` après `0024` : publication et validité, révisions, attribution, journal de modifications et provenance des campagnes. Les écritures administratives commencent en brouillon ; les valeurs par défaut SQL préservent la compatibilité des importeurs internes historiques. La visibilité historique est conservée, sans confirmer les tarifs.
- Les lectures publiques, l’orientation et la préinscription partagent `catalogue_visible`, avec dates évaluées en Tunisie. Un dossier historique conserve sa référence même si la formation est retirée. Les éditions périmées renvoient 409. Les plans vérifiés sont immuables via l’API ; une nouvelle empreinte source conserve et remplace l’ancien plan.
- Vérification : migration 0024→0025 réussie sur base jetable ; 42 tests catalogue/préinscription/outils/compatibilité réussis, puis test additionnel d’immutabilité des plans réussi ; quatre scénarios navigateur cumulés réussis ; typecheck et lint réussis.

## SA-86 — barèmes détaillés

- Migration `0026_payment_schedules` : `fee_schedule`, associations explicites aux programmes, échéanciers et tranches. Les tarifs historiques ne sont ni supprimés ni confirmés. Montants `NUMERIC(14,3)` / `Decimal`, chaînes décimales dans les API. Données originales, empreintes, réserves et note de vérification sont conservées.
- Backend : `schemas/payment.py`, `services/payments.py`, `api/v1/endpoints/admin_payments.py`. Interface : `AdminPaymentsPage.tsx`, `PaymentSchedules.tsx`. Le contrat `/programs/{code}/tariffs` ajoute `payment_schedules` ; les outils catalogue et le rendu financier déterministe consomment le même contrat.
- Publication soumise à vérification, devise confirmée, associations explicites, source, catégorie, concordance des totaux et des tranches, dates ou événements. Les données liées à un document retiré ou remplacé sont exclues ; la politique SA-67 est appliquée lors de leur usage agentique.
- Importeur `backend/scripts/import_payment_schedules.py` : validation hors ligne par défaut, dry run en lecture seule, application transactionnelle liée aux empreintes de source et de cible. Aucun chargement de `.env`. Une nouvelle source contradictoire est refusée ; aucune réécriture automatique de barème revu.
- La chaîne directe Neon `postgresql://USER:PASSWORD@HOST/DATABASE?sslmode=require&channel_binding=require` est acceptée. Seuls `sslmode=require`, `verify-ca` ou `verify-full`, et `channel_binding=require` (avec `sslmode` explicite) sont admis en paramètres de requête ; chacun au plus une fois. Les paramètres de cible (`host`, `hostaddr`, `port`, `dbname`, `user`, `service`), autres options, doublons, modes SSL faibles et cibles multiples restent refusés avant connexion. L'empreinte de cible dépend uniquement de l'hôte, du port, de la base et de l'utilisateur explicites, pas des paramètres TLS. Les autorisations de lecture/écriture, les deux empreintes revues pour `--apply`, la transaction et le mode lecture seule de `--dry-run` restent obligatoires. Cette correction a été vérifiée sans connexion à Neon.
- Vérification locale effective : 67 fiches et 138 échéanciers importés en brouillons à examiner, sans association automatique. Deuxième dry run : 0 modification en attente, 67 inchangés. Les 41 devises présumées, le conflit de montant et les trois échéanciers aux dates douteuses sont conservés. 36 tests financiers/catalogue réussis ; cinq scénarios navigateur cumulés réussis, dont le rendu mobile des décimales exactes.

### Déploiement ultérieur explicitement autorisé

Depuis la racine, après vérification privée de `DATABASE_URL`, point de restauration et autorisation de migration de la cible :

```powershell
uv run --no-project --with-requirements database/requirements.txt alembic -c database/alembic.ini current
uv run --no-project --with-requirements database/requirements.txt alembic -c database/alembic.ini upgrade 0026_payment_schedules
uv run --no-project --with-requirements database/requirements.txt alembic -c database/alembic.ini current
```

Depuis `backend`, en fournissant `DATABASE_URL` dans l’environnement du processus (sans l’imprimer) :

```powershell
uv run python -m scripts.import_payment_schedules --offline-check
uv run python -m scripts.import_payment_schedules --dry-run --authorize-database-read --actor-id <ADMIN_ID>
uv run python -m scripts.import_payment_schedules --apply --authorize-database-read --authorize-database-write --actor-id <ADMIN_ID> --expected-source-sha256 <SOURCE_SHA256_DU_DRY_RUN> --expected-target-sha256 <TARGET_SHA256_DU_DRY_RUN>
uv run python -m scripts.import_payment_schedules --dry-run --authorize-database-read --actor-id <ADMIN_ID>
```

Ces commandes n’autorisent aucune écriture sur Neon dans ce chantier. La révision attendue est exactement `0026_payment_schedules`. L’import ne publie rien. L’original PDF des frais n’est pas fourni dans le dépôt : les transcriptions ne suffisent pas à lever les réserves officielles. Le modèle permet néanmoins de gérer et afficher intégralement des échéanciers vérifiés ; les limitations restantes concernent les données et leur confirmation.

## SA-97 — suivi des candidats

- API : `api/v1/endpoints/staff_candidates.py`, modèles `schemas/staff_tracking.py`, services `services/staff_tracking.py` et `services/staff_scope.py` sous `backend/app`.
- `GET /staff/candidates` filtre avant comptage/pagination par recherche nom/e-mail/ID, établissement, formation, statut de candidature, dates du rendez-vous et état de l’entretien. `GET /staff/candidates/{id}/activity` donne les démarches autorisées, rendez-vous, progression et liens vers les rapports existants.
- Interface : `StaffCandidatesPage.tsx`, `CandidateActivity.tsx`, intégration dans `StaffDossierPage.tsx` et navigation. Le profil reste consultable par URL numérique directe.
- Admin : profils candidats IIT/ISB, y compris sans candidature. Interviewer : règle existante `interview_scheduled`, avec propriété du créneau lorsqu’une réservation existe ; les dossiers historiques non réservés conservent la règle précédente. La règle est partagée avec la lecture individuelle du profil. Chaque activité est filtrée séparément ; aucun historique privé de conversation, corrigé ou secret n’est retourné par ces nouveaux endpoints.
- Vérification réelle : dossier avec candidatures réservées par deux interviewers et un brouillon privé ; l’interviewer ne voit que sa candidature, les filtres et totaux excluent l’autre périmètre, l’admin voit les trois démarches et les candidats sans candidature. Un accès direct hors périmètre renvoie 404.

## Résultats consolidés et recette reproductible

- 62 tests de régression ciblés réussis : migrations, rendez-vous/concurrence, préinscription, politique SA-67, réponses sourcées, propositions guidées et suivi.
- 43 autres tests réussis : orientations API, catalogue, barèmes/import idempotent, documents/indexation, suivi, équivalence et évaluations. Les fixtures exécutant le backend courant migrent désormais à `head` ; les tests historiques de migration restent explicites.
- Contrat OpenAPI maintenu/runtime : un test additionnel réussi, avec résolution des références du fragment. Les deux lots backend ci-dessus se recoupent sur le suivi et ne constituent pas un total de tests uniques.
- Frontend : typecheck, lint, build de production et 16 scénarios Playwright réussis ; les six scénarios de gestion ont été réexécutés avec succès après les derniers ajustements de focus et de rendu mobile. Les réponses IA des tests navigateur sont déterministes ; cela ne prouve pas l’inférence réelle.
- Navigateur avec vrai backend/base jetable : connexion admin, création d’une formation en brouillon, import PDF et publication avec job réellement en attente ; listes documents/catalogue/barèmes/candidats et dashboard à 1440 et 390 px sans erreur de page, alerte API ni débordement horizontal. Inscription candidat, clarification et recommandation d’un programme synthétique avec conditions bac Math vérifiées par le moteur SA-66 sans LLM.
- PostgreSQL jetable migré de zéro jusqu’à `0024`, puis `0025` et `0026`. Test additionnel de retour à `0024` et réapplication à head avec IDs de programmes, candidature et tarif non confirmé préservés. Aucune connexion ni écriture Neon.

Pour SA-100/101/102, sur une nouvelle base jetable migrée à head : créer des comptes synthétiques admin, deux interviewers et deux candidats ; créer un programme sourcé et ses conditions ; vérifier brouillon→publication→retrait dans API publique et orientation. Importer les 67 fiches en revue puis répéter le dry run. Créer séparément un barème entièrement synthétique vérifié avec trois décimales et échéances date/événement, le publier puis vérifier catalogue et outil `get_tariffs`. Importer un PDF lisible, publier, lancer `uv run python -m scripts.run_indexer --once`, contrôler jobs et passages, remplacer le fichier, retirer puis republier ; tester panne et relance sans doublons. Réserver des créneaux par des candidats distincts et vérifier listes, filtres et refus inter-comptes. Les fixtures des tests sont synthétiques et ne sont pas un seed de déploiement.

Restent à Khaled : génération réelle d’embeddings, retrieval/citations après changement de version, explication multilingue et appel réel des outils par Ollama. Les poids et Ollama n’ont pas été installés. Les réserves financières exigent une source officielle et validation humaine, pas une correction implicite par le modèle.

Nettoyage effectué : services locaux arrêtés, fichier PDF synthétique identifié par empreinte supprimé, conteneur PostgreSQL jetable arrêté et supprimé automatiquement. Les données synthétiques de ce conteneur ne constituent pas des données de déploiement.
