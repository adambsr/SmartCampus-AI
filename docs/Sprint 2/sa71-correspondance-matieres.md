# SA-71 — Correspondance des matières (plans d'études officiels)

## Objectif

Comparer les matières d'un candidat (dossier SA-70 relu) avec le plan d'études officiel du
cycle ingénieur visé, et rendre un `EquivalenceResult` indicatif pour SA-72. Le contrat est
dans [sa70-sa71-sa72-equivalence-contract.md](sa70-sa71-sa72-equivalence-contract.md).
Ce résultat n'est jamais une décision académique.

```python
from app.services.equivalence_matching import compare
result = compare(conn, request)                                  # année 1, matières communes
result = compare(conn, request, MatchingThresholds(equivalent=0.8, partial=0.55),
                 target_year=3, track="GLID")
```

## Données officielles

Source : les PDF officiels publiés sur iit.tn, fournis dans le corpus V3 (dossier
`04_plans_etudes_SA71_hors_index`). Un fichier JSON par programme dans `database/curricula/`,
avec pour chaque matière la page du PDF, et pour chaque plan le nom, l'URL et l'empreinte
SHA-256 du PDF.

| Programme | PDF | Année universitaire | Crédits | Heures | Codes | Matières |
|---|---|---|---|---|---|---|
| IIT-ING-GI | Plan_EtudeGI_1_Corrige.pdf | non indiquée (publié 02/2026) | oui, système non précisé | oui (sauf stages S6) | non | 121 (parcours GLID et ARSI à partir de l'année 2) |
| IIT-ING-GC | plan-detude-2025_2026-GC.pdf | 2025-2026 | non | non | oui | 83 (options Bâtiments, Ponts et chaussées, Ouvrages maritimes en année 3) |
| IIT-ING-GIND | Plan_EtudeIndus_1.pdf | non indiquée (publié 01/2026) | oui, système non précisé | non | non | 77 |
| IIT-ING-GM | Plan_EtudeMeca_1.pdf | non indiquée (publié 01/2026) | ECTS | non | non | 92 |
| IIT-ING-GP | Plan_EtudeProcedes_1.pdf | non indiquée (publié 01/2026) | oui, système non précisé | non | non | 94 |

Règles : une valeur absente du PDF reste `null` (jamais 0, jamais devinée). Les anomalies
imprimées sont gardées telles quelles avec une note : code GC2 112 imprimé deux fois (GC),
deux « Mini-projet 4 » (GC, Bâtiments), matières alternatives ancien / nouveau programme (GM S4).
Contrôles faits : totaux de crédits par semestre (GI et GIND = 30 ; GM et GP gardés tels
qu'imprimés), options, pages.

## Stockage (migration 0017_study_plans)

- `program_study_plan` : un plan par PDF source (`program_id`, `status` draft / verified /
  superseded, `academic_year`, `credit_system`, notes, `source_file`, `source_url`,
  `source_sha256`, `verified_at`). Un seul plan `verified` par programme.
- `program_subject` : une ligne par matière (`subject_key`, `official_code`, `year_level`,
  `semester`, `track`, `option_group`, `module`, `name`, `credits`, `hours`, `source_page`, `note`).

Chargement (depuis `backend/`) :

```bash
uv run python -m scripts.load_study_plans            # vérifie les fichiers, n'écrit rien
uv run python -m scripts.load_study_plans --write    # charge dans DATABASE_URL (idempotent)
```

Sur Neon : seulement après accord d'Adam et déploiement de 0017. Un nouveau PDF vérifié
remplace l'ancien plan (marqué `superseded`).

## Méthode `sa71-v1`

1. **Plan cible** : plan `verified` du programme. Absent → `insufficient_evidence` + avertissement.
   Périmètre : l'année `target_year`, matières obligatoires communes, plus celles du parcours
   choisi. Les options ne sont pas exigées.
2. **Matières du candidat** : les matières non validées (`passed = false`) ne comptent pas.
   Si aucune matière n'a d'heures, de crédits ou de contenu → `insufficient_evidence`.
3. **Similarité de contenu** : intitulés normalisés (accents, casse, mots vides, numéros),
   petit glossaire anglais → français, mots pondérés par leur rareté dans le plan (un mot
   commun comme « données » pèse moins qu'un mot distinctif). Le syllabus (description,
   mots-clés) peut aussi justifier une correspondance.
4. **Affectation** : chaque matière du candidat soutient sa meilleure cible (similarité ≥ 0,4)
   et jusqu'à 2 autres cibles à moins de 0,1. Ses heures sont alors partagées entre elles,
   jamais comptées deux fois.
5. **Score** : 0,6 × contenu + 0,25 × ratio d'heures + 0,15 × ratio de crédits (ratios plafonnés
   à 1, uniquement quand les deux côtés sont connus et, pour les crédits, dans le même système).
   `equivalent` ≥ seuil équivalent, `partial` ≥ seuil partiel, sinon pas de correspondance.
   Une cible soutenue uniquement par des intitulés sans heures, crédits ni contenu reçoit
   `insufficient_evidence` (pas de conclusion sur un simple nom).
6. **Résultat** : `overall_rate` = moyenne pondérée (crédits si tous connus, sinon heures, sinon
   poids égaux) avec 1 pour équivalent, le score pour partiel, 0 sinon. `coverage` compte
   chaque matière une seule fois. `confidence` dépend de l'année universitaire, des unités du
   plan et de la part de correspondances mesurées. Avertissements en français.

## Ce qui manque (à demander, jamais inventé)

- Année universitaire d'application de GI, GIND, GM et GP.
- Système de crédits de GI, GIND et GP.
- Volumes horaires de GC, GIND, GM et GP ; crédits de GC.

## Tests

- `backend/tests/test_equivalence_matching.py` : fichiers officiels, règles de matching (sans base) ;
  chargement et `compare` sur une base locale (`DOCUMENTS_TEST_DATABASE_URL`, jamais Neon).
- `database/tests/test_study_plans_migration.py` : SQL généré hors ligne, contraintes sur une base
  locale jetable.
- Les dossiers candidats des tests sont fictifs ; ils ne sont jamais chargés dans Neon.
