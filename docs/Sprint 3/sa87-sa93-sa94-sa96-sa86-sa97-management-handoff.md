# Sprint 3 — intégration orientation et gestion

## Périmètre et contrats

Implémentation séquentielle SA-87, SA-93, SA-94, SA-96, SA-86 et SA-97 sur `feature/sprint3-management-integration`. Les documents historiques de backlog restent inchangés. Les nouvelles opérations sont décrites par le fragment `docs/Sprint 1/SA-5_Sprint3.json`, référencé depuis le contrat SA-5 maintenu. Régénération depuis `backend` : `python -m scripts.export_sprint3_openapi`.

## SA-87 — orientation

- Interface : `frontend/src/pages/CandidateOrientationPage.tsx`, navigation candidat et lien depuis le tableau de bord.
- API : `POST /api/v1/candidates/me/orientation` dans `backend/app/api/v1/endpoints/candidates.py`. Réutilise `RecommendArgs`, `ToolResult` et le moteur déterministe SA-66 ; applique le drapeau catalogue et la politique SA-67.
- Le formulaire ne modifie pas le profil enregistré. Aucune candidature n'est créée par une recommandation. Le niveau « autre » conserve la demande de précision existante.
- Vérification initiale : deux tests API d'autorisation/validation/politique ; typecheck et lint réussis. Le test navigateur couvre clarification, raisons et lien de préinscription.

## Recette IA réelle — Khaled

## SA-93 — documents

`frontend/src/pages/AdminDocumentsPage.tsx` et le client `frontend/src/services/api/management.ts` utilisent les API SA-41/42 pour la liste filtrée/paginée, l'import PDF/DOCX, l'édition, les versions, téléchargements historiques et publication/retrait confirmés. Aucun nouveau stockage ni migration. Vérification : 20 tests API, dont le cycle documentaire réel sur PostgreSQL/pgvector jetable à `0024`, réussis ; deux scénarios navigateur cumulés réussis, typecheck et lint réussis.

## Recette IA réelle — Khaled

Activer les outils catalogue dans le déploiement pilote puis vérifier une conversation propriétaire avec niveau manquant, un bac Math intéressé par le logiciel, une filière incompatible et une source indisponible. Contrôler l'appel réel de `recommend_programs`, les raisons et sources retournées, puis désactiver l'outil via SA-67 et vérifier le refus. La passerelle doit accepter le champ `tools` ; l'ancienne passerelle Kaggle avait retourné HTTP 400 pour ce champ. Aucun modèle n'est installé par ce chantier.

## SA-94 ? suivi vectoriel

Le r?sum? d?indexation est ajout? ? `DocumentSummary` et calcul? dans la requ?te des documents, sans requ?te HTTP par ligne. `DocumentIndexing.tsx` lit les jobs et changements SA-48/49, relance via SA-50 et actualise les traitements actifs toutes les cinq secondes. Aucun pourcentage artificiel. Les r?sultats `superseded`, `removed` et `indexed` restent distincts. 29 tests documentaires/indexation r?ussis sur PostgreSQL jetable avec vrais extraction/d?coupage et embeddings d?terministes. La recette Ollama doit v?rifier embeddings r?els, retrieval de la nouvelle version et exclusion imm?diate apr?s retrait ou d?sactivation SA-67.
