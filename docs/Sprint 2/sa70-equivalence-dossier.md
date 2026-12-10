# SA-70 · Dossier de demande d’équivalence

Un candidat connecté choisit une formation active de niveau ingénieur depuis **Mes demandes d’équivalence**. Il peut déposer un relevé ou un descriptif, lancer l’extraction, corriger ou saisir les matières et confirmer les données enregistrées. La saisie manuelle peut être confirmée sans dépôt dès qu’une matière valide est présente. La préinscription et les campagnes d’admission relèvent de SA-74.

## Données et accès

Les routes de l’[API SA-5](../Sprint%201/SA-5_OpenAPI.yaml) se trouvent sous **Équivalence candidat**. Le compte authentifié détermine le propriétaire. Les opérations d’écriture sur un dossier existant exigent sa version courante. Une mutation effective invalide la confirmation et augmente la version une fois. Le candidat peut associer plusieurs pièces à une matière. Après remplacement, l’ancienne pièce reste téléchargeable par son propriétaire. Les références à cette pièce doivent être corrigées avant de confirmer.

La migration additive **0012_equivalence_dossier** suit **0011_document_management**. Les relations entre dossiers, pièces, matières et citations sont contrôlées par PostgreSQL. Le service Python **get_confirmed_equivalence_input** construit l’[entrée partagée SA-71](sa70-sa71-sa72-equivalence-contract.md) à partir de la version confirmée. Les décisions académiques restent du ressort de SA-72.

## Pièces et extraction

Les fichiers PDF et DOCX sont limités à 10 Mio par pièce et 20 fichiers par dossier, pièces remplacées comprises. Le traitement limite les PDF à 100 pages, les DOCX à 2 000 entrées et 50 Mio décompressés, et chaque appel au lecteur à 15 secondes. Le résultat de lecture SA-44 et l’extraction académique ont des états distincts. Une copie numérisée peut être remplacée ou complétée manuellement. Les valeurs ambiguës sont conservées comme éléments de preuve et restent non renseignées dans les champs structurés.

La proposition générique SA-5 couvre également les images, l’analyse antimalware et une politique de conservation. Les routes SA-70 couvrent les relevés et descriptifs PDF ou DOCX avec téléchargement privé en pièce jointe. L’analyse antimalware a été différée pour SA-70. Les pièces et leurs données restent hors de la base documentaire institutionnelle.

## Déploiement

### Base Neon par défaut · 10 décembre 2026

Le 10 décembre 2026, SA-70 a été fusionné dans `preprod` (`841d757`). La
migration `0012_equivalence_dossier` a été appliquée avec succès à la
branche Neon par défaut.

La vérification post-déploiement a confirmé la révision Alembic
`0012_equivalence_dossier` et la présence des quatre nouvelles tables
`equivalence_request`, `equivalence_document`, `equivalence_subject` et
`equivalence_subject_source`. Leurs contraintes et leurs index ont été
vérifiés. Les nombres de lignes des tables préexistantes étaient identiques
avant et après la migration.

### Configuration restante sur l’hôte de préproduction

- Configurer **EQUIVALENCE_STORAGE_DIR** sur un volume persistant réservé au compte de service. Monter le même volume pour tous les processus backend et le séparer de **DOCUMENT_STORAGE_DIR**. En développement, le dossier par défaut est **backend/storage/equivalence**.
- Pour activer l’analyse des blocs non structurés, configurer **EQUIVALENCE_OLLAMA_URL** sur Ollama en boucle locale ou sur l’hôte Docker local, avec le modèle **LLM_MODEL** installé localement. Bloquer les sorties externes du service Ollama. Sans ce réglage, les tableaux reconnus restent extractibles et la saisie manuelle reste disponible.
- Vérifier la persistance des fichiers après redémarrage, le téléchargement par le propriétaire et l’isolation entre comptes. En cas d’interruption pendant l’écriture, comparer les clés de stockage présentes en base aux fichiers du volume avant de supprimer un fichier sans référence. Effectuer ce contrôle hors des écritures concurrentes et respecter la politique de conservation approuvée.
- Les tests PostgreSQL s’exécutent uniquement sur une instance locale jetable avec pgvector, selon la procédure d’activation déjà utilisée pour les migrations. La migration partagée doit être autorisée séparément.

## Vérification d’intégration du 10 décembre 2026

Vérification effectuée sur `service/sa70-equivalence` à partir du commit
`7aab4e4`, avec des comptes et des documents synthétiques.

| Vérification | Résultat |
|---|---|
| Migration PostgreSQL | La base Neon de test isolée est passée de `0011_document_management` à `0012_equivalence_dossier`. Les quatre tables SA-70 et leurs contraintes ont été vérifiées. Les nombres de lignes existantes ont été conservés. |
| API et PostgreSQL | L’isolation des dossiers et des fichiers a été vérifiée avec deux comptes. La clé étrangère a rejeté une pièce d’un autre dossier. Deux modifications concurrentes de la même version ont donné HTTP 200 et 409. |
| Cycle du dossier | L’extraction et la confirmation répétées ont rendu le même état. Le remplacement a invalidé la confirmation et conservé la pièce d’origine. Une erreur de contrainte provoquée après déplacement d’un fichier a annulé l’écriture et supprimé le fichier provisoire. |
| Tableau de bord réel | Dans Edge, un candidat a créé un dossier, déposé un DOCX, extrait les matières avec Ollama, corrigé une note, ajouté puis retiré une matière et confirmé le dossier. Le service a reconstruit un `EquivalenceInput` valide à partir des données enregistrées. La vue mobile à 390 × 844 a affiché le dossier confirmé et la note corrigée. |
| Persistance et nettoyage | Après redémarrage de FastAPI, le propriétaire a téléchargé la pièce et le second candidat a reçu HTTP 404. Les comptes, dossiers et fichiers synthétiques de la vérification ont été supprimés. Les nombres de lignes avant et après le test correspondent. |

L’inférence locale avec `qwen3.5:9b` a pris **36,4 s** pour le relevé DOCX et
**19,5 s** pour le descriptif PDF après chargement du modèle. Les valeurs dont
le barème ou le système de crédits était inconnu sont restées vides. Le
descriptif PDF a conservé sa référence à la page 1. La requête d’extraction
depuis le navigateur a terminé en **29,1 s**.

**Point ouvert.** Lors du premier essai avec le modèle froid, un relevé DOCX
a atteint la limite de 45 s et a produit le diagnostic `model_timeout`. Le
même relevé a été extrait après chargement du modèle. Un test avec un port
local sans serveur a produit `model_unavailable`. Les réponses invalides et
les extraits non fondés ont été vérifiés par des tests automatisés avec des
réponses simulées.

La suite backend hors base a donné **146 tests réussis et 23 ignorés**. Les
**14 tests catalogue et admissions** ont ensuite réussi sur Neon de test
en lecture seule. Les neuf autres tests backend nécessitent PostgreSQL
local. La suite de migrations hors base a donné **18 tests réussis et sept
ignorés**. Le typecheck, le lint et la compilation du frontend ont réussi.
Les suites qui exigent une base locale ont conservé leurs protections.

### Contre-vérification sur PostgreSQL local et Ollama

La branche Neon de test était déjà à `0012_equivalence_dossier` à l’ouverture
de cette session. La révision, les quatre tables, leurs contraintes et les
extensions `vector` et `pgcrypto` ont été contrôlées sur cette branche.
Le passage `0011_document_management` → `0012_equivalence_dossier` et la
conservation des lignes existantes ont été vérifiés sur PostgreSQL 17
jetable avec pgvector. La génération SQL hors ligne a également réussi.

| Contrôle | Résultat de la contre-vérification |
|---|---|
| Suite backend hors base | 146 réussites, neuf tests PostgreSQL laissés aux suites dédiées. |
| Migrations et API sur PostgreSQL local | 35 réussites, dont le cycle SA-70, la concurrence de deux écritures sur une même version, l’isolation des références et les régressions de rendez-vous. |
| Documents officiels sur PostgreSQL local | Quatre réussites sur une instance déjà migrée. |
| Catalogue et admissions sur Neon de test | 14 réussites avec les transactions en lecture seule. |
| Frontend | Typecheck, lint et compilation réussis. |

Les fixtures sans en-tête de matière reconnu ont sollicité le modèle local
`qwen3.5:9b` (`think=false`). Le relevé DOCX a donné « Applied Statistics »,
16/20, 42 h et 4 ECTS en 22,34 s. Le descriptif « Digital Systems » a donné
36 h et « Boolean algebra and combinational circuits. » en 23,98 s pour le
PDF et 19,58 s pour le DOCX. Les champs inconnus sont restés nuls, la page 1
du PDF et l’absence de pagination du DOCX ont été conservées, et les
résultats ont passé la validation des schémas SA-71.

Au premier appel, le relevé PDF a donné `model_timeout` après 45,82 s pour
un budget de 45 s. Un nouvel essai avec le modèle chargé, depuis le
navigateur, a extrait ce relevé en 26,36 s de bout en bout. Un port local
sans service a donné `model_unavailable`. La réponse invalide et l’extrait
sans preuve ont été exercés par injection dans les tests backend. La
latence au premier appel reste à vérifier sur l’hôte de préproduction.

La contre-vérification dans Edge a utilisé le frontend Vite, FastAPI,
Neon de test et Ollama local. Le parcours complet a réussi en vue bureau
(1440 × 900, relevé PDF extrait en 21,87 s) et mobile (390 × 844, descriptif
DOCX extrait en 21,15 s). Les deux candidats ont corrigé une matière,
ajouté puis retiré une saisie manuelle et confirmé leur dossier. Les
appels répétés d’extraction et de confirmation ont conservé le même état.
Le service a reconstruit un `EquivalenceInput` de version 7 depuis les
lignes enregistrées pour chacun des deux dossiers.

Le second candidat a reçu HTTP 404 en accédant au dossier et à la pièce
du premier. Les téléchargements étaient des pièces jointes privées sans
mise en cache, et les deux propriétaires ont récupéré des fichiers
identiques après redémarrage de FastAPI. Une erreur injectée après
l’écriture d’un fichier a confirmé l’annulation des lignes et la
suppression du fichier. Les lignes et fichiers synthétiques ont été
retirés, les nombres de lignes correspondent à l’état initial, et la
révision Neon de test est restée à `0012_equivalence_dossier`.
