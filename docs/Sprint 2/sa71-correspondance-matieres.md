# SA-71 — Correspondance des matières (plans d'études officiels)

## Objectif

Comparer les matières d'un candidat (dossier SA-70 relu) avec le plan d'études officiel du
cycle ingénieur visé, et rendre un `EquivalenceResult` indicatif pour SA-72. Le contrat est
dans [sa70-sa71-sa72-equivalence-contract.md](sa70-sa71-sa72-equivalence-contract.md).
Ce résultat n'est jamais une décision académique.

```python
from app.services.equivalence_matching import compare
result = compare(conn, request)            # request.target_year = 1 par défaut
result = compare(conn, request, MatchingThresholds(equivalent=0.8, partial=0.55))
# avec request.target_year = 3 et request.target_track = "GLID"
```

`result.scope` indique ce qui a été comparé : année, parcours, identifiant du plan, fichier
source, URL, SHA-256, date de vérification sur le PDF, année imprimée et année confirmée.
Ces champs (`target_year`, `target_track`, `scope`) sont une **extension du contrat
validée avec Adam le 12 décembre 2026** ; leurs valeurs par défaut gardent les entrées SA-70 valides.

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
deux « Mini-projet 4 » (GC, Bâtiments). En GM S4, « Marketing (nouveau programme) » et
« Accompagnement à la création de start-up (ancien programme) » sont des matières au choix :
elles forment un groupe au choix et ne sont pas exigées.

**Vérifié ≠ confirmé.** Chaque fichier distingue :
- `verification` : données contrôlées sur le PDF officiel (statut `verified`, date du contrôle) ;
- `source_academic_year` : année imprimée dans le PDF (seul GC en indique une) ;
- `applicability.confirmed_academic_year` : année pour laquelle quelqu'un a confirmé que le plan
  s'applique. Elle est vide pour les 5 plans, car l'administration ne fournit pas les plans.
  Le résultat le signale toujours dans un avertissement.
Contrôles faits : totaux de crédits par semestre (GI et GIND = 30 ; GM et GP gardés tels
qu'imprimés), options, pages.

## Stockage (migration 0017_study_plans)

- `program_study_plan` : un plan par PDF source (`program_id`, `status` draft / verified /
  superseded, `source_verified_at`, `source_academic_year`, `confirmed_academic_year` +
  `applicability_confirmed_at`, `credit_system`, notes, `source_file`, `source_url`,
  `source_sha256`, `content_sha256`). Un seul plan `verified` par programme.
- `program_subject` : une ligne par matière (`subject_key`, `official_code`, `year_level`,
  `semester`, `track`, `option_group`, `module`, `name`, `credits`, `hours`, `source_page`, `note`,
  `created_at`, `updated_at`).

Chargement (depuis `backend/`) :

```bash
uv run python -m scripts.load_study_plans            # vérifie les fichiers, n'écrit rien
uv run python -m scripts.load_study_plans --write    # charge dans DATABASE_URL (idempotent)
```

L'import des 5 plans se fait en une seule transaction (tout ou rien). Un fichier inchangé
(même `content_sha256`) n'écrit rien. Un fichier modifié ne met à jour que les matières qui
changent : les identifiants (clé `subject_key`) et les dates des autres sont conservés.
Un nouveau PDF vérifié remplace l'ancien plan (marqué `superseded`).
Sur Neon : seulement après accord d'Adam et déploiement de 0017.

## Méthode `sa71-v1`

1. **Plan cible** : plan `verified` du programme. Absent → `insufficient_evidence` + avertissement.
   Périmètre : l'année `target_year`, matières obligatoires communes, plus celles du parcours
   choisi. Si l'année a des parcours, un parcours valide est obligatoire : absent ou inconnu →
   `insufficient_evidence` (jamais de taux calculé en silence sur les seules matières communes).
   Un parcours donné pour une année sans parcours est aussi refusé. Les matières optionnelles
   ou au choix ne sont pas exigées ; leur nombre est indiqué dans `scope`.
2. **Matières du candidat** : les matières non validées (`passed = false`) ne comptent pas.
   Si aucune matière n'a d'heures, de crédits ou de contenu → `insufficient_evidence`.
3. **Similarité de contenu** : intitulés normalisés (accents, casse, mots vides, numéros),
   petit glossaire anglais → français, mots pondérés par leur rareté dans le plan (un mot
   commun comme « données » pèse moins qu'un mot distinctif). Le syllabus (description,
   mots-clés) peut aussi justifier une correspondance.
4. **Affectation** : chaque matière du candidat soutient sa meilleure cible (similarité ≥ 0,4)
   et jusqu'à 2 autres cibles à moins de 0,1. Ses heures sont alors partagées entre elles,
   jamais comptées deux fois.
5. **Preuve exploitable ≠ donnée disponible** : une correspondance doit s'appuyer sur au moins
   une preuve exploitable : des heures comparables (connues des deux côtés), des crédits
   comparables (même système), ou un programme de cours qui couvre la matière. Des heures
   alors que le plan n'en donne pas, ou des crédits dans un autre système, ne comptent pas :
   sans autre preuve, la cible reçoit `insufficient_evidence`, même avec un intitulé identique.
6. **Score** : 0,6 × contenu + 0,25 × ratio d'heures + 0,15 × ratio de crédits (ratios plafonnés
   à 1, uniquement quand ils sont exploitables). `equivalent` ≥ seuil équivalent **et** aucune
   valeur mesurée sous 70 % du plan (heures ou crédits) ; sinon `partial` ≥ seuil partiel ;
   en dessous, pas de correspondance.
7. **Résultat** : `overall_rate` = moyenne pondérée (crédits si tous connus, sinon heures, sinon
   poids égaux) avec 1 pour équivalent, le score pour partiel, 0 sinon. `coverage` compte
   chaque matière une seule fois. `confidence` dépend de l'année confirmée, des unités du
   plan et de la part de correspondances mesurées. Un résultat `insufficient_evidence` garde
   ses correspondances insuffisantes dans `matches` pour la traçabilité. Avertissements en français.

## Ce qui manque (à demander, jamais inventé)

- Confirmation de l'année universitaire d'application pour les 5 plans (année imprimée
  seulement pour GC : 2025-2026).
- Système de crédits de GI, GIND et GP.
- Volumes horaires de GC, GIND, GM et GP ; crédits de GC.

## Tests

- `backend/tests/test_equivalence_matching.py` : fichiers officiels, règles de matching (sans base) ;
  chargement et `compare` sur une base locale (`DOCUMENTS_TEST_DATABASE_URL`, jamais Neon).
- `database/tests/test_study_plans_migration.py` : SQL généré hors ligne, contraintes sur une base
  locale jetable.
- Les dossiers candidats des tests sont fictifs ; ils ne sont jamais chargés dans Neon.
