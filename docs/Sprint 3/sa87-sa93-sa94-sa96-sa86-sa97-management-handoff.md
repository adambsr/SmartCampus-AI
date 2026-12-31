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
