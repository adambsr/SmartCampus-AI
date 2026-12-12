# Catalogue enrichment field review

This is the exact reviewed descriptive patch against the supplied pre-import Neon export. The **22-programme, 64-field descriptive patch was applied and verified on 12 December 2026 at 22:07:12 WAT (21:07:12 UTC)**. The before/after values below remain the original approved comparison; the portable manifest and its baseline are unchanged. See the [deployment and verification record](catalogue-enrichment-deployment.md).

The nine excluded programmes and all admission, academic-year, programme-reconciliation and tariff proposals below remain unchanged or review-only. Successful deployment of descriptive information does not confirm those held academic claims.

Dataset SHA-256: `2a02c4203a955c4372353a9064043680c1ed50b40b4b70ba081c73ac38562074`

Baseline export: `2026-12-12T18:53:21.794987+00:00`; revision `0016_grounded_message_metadata`.

## Inventory and field comparison

| Field | Pre-import export | Applied outcome |
|---|---|---|
| description | 31 NULL | 22 descriptions with an undated-source caveat |
| key_modules | 31 NULL | 21 nonempty indicative arrays |
| career_outcomes | 31 NULL | 13 nonempty indicative arrays |
| source_url | 31 historical values | 8 replacements, old URLs retained below |
| duration_years | 27 NULL; 2/6/3/2 for Prepa/Architecture/LBA/MBA | unchanged; Architecture remains unverified |
| credits / start_month | all NULL | unchanged |
| language / labels / names / levels / active flags / IDs | historical values | unchanged |
| admissions / backgrounds / specializations / fees / pathways / campaigns | snapshot values | unchanged |

## Exact applied descriptive changes

### IIT-PREPA (ID 1)

| Field | Before | After |
|---|---|---|
| description | null | "Préparation scientifique aux études d’ingénieur. Informations descriptives issues du site officiel, relevées le 12/12/2026, sans année universitaire confirmée. Modules et débouchés indicatifs et non exhaustifs ; ouverture de la cohorte à confirmer." |
| key_modules | null | ["Analyse", "algèbre", "physique", "chimie", "informatique", "langues"] |
| source_url | "https://iit.tn/filieres-ingenieur/cycle-preparatoire/" | "https://iit.tn/prepa/" |

Evidence: `official_undated`; source https://iit.tn/prepa/; passages `SC-V3-001`.

Descriptive enrichment only; no confirmed cohort. Source arrays are indicative, not a study plan.

### IIT-ING-GI (ID 2)

| Field | Before | After |
|---|---|---|
| description | null | "Formation à la conception de systèmes logiciels, aux infrastructures numériques et à l’exploitation des données. Informations descriptives issues du site officiel, relevées le 12/12/2026, sans année universitaire confirmée. Modules et débouchés indicatifs et non exhaustifs ; ouverture de la cohorte à confirmer." |
| key_modules | null | ["Génie logiciel", "architecture applicative", "bases de données", "réseaux", "cybersécurité", "intelligence artificielle"] |
| career_outcomes | null | ["Développement logiciel", "architecture logicielle", "analyse de données", "DevOps", "cybersécurité"] |
| source_url | "https://iit.tn/filieres-ingenieur/genie-informatique/" | "https://iit.tn/filieres-ingenieur/genie-informatique-2/" |

Evidence: `official_undated`; source https://iit.tn/filieres-ingenieur/genie-informatique-2/; passages `SC-V3-002`.

Descriptive enrichment only; no confirmed cohort. Source arrays are indicative, not a study plan.

### IIT-ING-GC (ID 3)

| Field | Before | After |
|---|---|---|
| description | null | "Conception, réalisation, entretien et gestion des infrastructures, avec une orientation vers la durabilité. Informations descriptives issues du site officiel, relevées le 12/12/2026, sans année universitaire confirmée. Modules et débouchés indicatifs et non exhaustifs ; ouverture de la cohorte à confirmer." |
| key_modules | null | ["Structures", "hydraulique", "BIM", "SIG", "matériaux", "géotechnique"] |
| career_outcomes | null | ["Gestion de chantier", "ingénierie structurelle", "génie environnemental"] |

Evidence: `official_undated`; source https://iit.tn/filieres-ingenieur/genie-civil/; passages `SC-V3-003`.

Descriptive enrichment only; no confirmed cohort. Source arrays are indicative, not a study plan.

### IIT-ING-GIND (ID 4)

| Field | Before | After |
|---|---|---|
| description | null | "Organisation et optimisation de la production, de la maintenance et des flux logistiques. Informations descriptives issues du site officiel, relevées le 12/12/2026, sans année universitaire confirmée. Modules et débouchés indicatifs et non exhaustifs ; ouverture de la cohorte à confirmer." |
| key_modules | null | ["Gestion de production", "maintenance", "logistique"] |
| career_outcomes | null | ["Industrie", "conseil", "transport", "recherche et développement"] |

Evidence: `official_undated`; source https://iit.tn/filieres-ingenieur/genie-industriel/; passages `SC-V3-004`.

Descriptive enrichment only; no confirmed cohort. Source arrays are indicative, not a study plan.

### IIT-ING-GM (ID 5)

| Field | Before | After |
|---|---|---|
| description | null | "Conception et optimisation des systèmes mécaniques durant le cycle de vie des produits. Informations descriptives issues du site officiel, relevées le 12/12/2026, sans année universitaire confirmée. Modules et débouchés indicatifs et non exhaustifs ; ouverture de la cohorte à confirmer." |
| key_modules | null | ["Modélisation", "fabrication", "matériaux", "mécatronique"] |
| career_outcomes | null | ["Maintenance", "production", "bureau d’études", "R&D", "construction métallique", "énergétique"] |

Evidence: `official_undated`; source https://iit.tn/filieres-ingenieur/genie-mecanique/; passages `SC-V3-005`.

Descriptive enrichment only; no confirmed cohort. Source arrays are indicative, not a study plan.

### IIT-ING-GP (ID 6)

| Field | Before | After |
|---|---|---|
| description | null | "Ingénierie des transformations de matière et d’énergie, intégrant calcul et simulation. Informations descriptives issues du site officiel, relevées le 12/12/2026, sans année universitaire confirmée. Modules et débouchés indicatifs et non exhaustifs ; ouverture de la cohorte à confirmer." |
| key_modules | null | ["Phénomènes de transfert", "opérations unitaires", "simulation"] |
| career_outcomes | null | ["Fabrication", "méthodes", "QHSE", "gestion de projets", "R&D"] |
| source_url | "https://iit.tn/filieres-ingenieur/genie-des-procedes/" | "https://iit.tn/genie-des-procedes/" |

Evidence: `official_undated`; source https://iit.tn/genie-des-procedes/; passages `SC-V3-006`.

Descriptive enrichment only; no confirmed cohort. Source arrays are indicative, not a study plan.

### IIT-LIC-GLSI (ID 7)

| Field | Before | After |
|---|---|---|
| description | null | "Développement et déploiement de logiciels modernes. Informations descriptives issues du site officiel, relevées le 12/12/2026, sans année universitaire confirmée. Modules et débouchés indicatifs et non exhaustifs ; ouverture de la cohorte à confirmer." |
| key_modules | null | ["POO", "développement web/mobile", "tests", "bases de données", "cloud", "DevOps", "BI"] |
| career_outcomes | null | ["Développement full-stack", "développement mobile", "DevOps", "analyse fonctionnelle", "gestion de projets"] |

Evidence: `official_undated`; source https://iit.tn/genie-logiciel-systemes-intelligents/; passages `SC-V3-007`.

Descriptive enrichment only; no confirmed cohort. Source arrays are indicative, not a study plan.

### IIT-LIC-RC (ID 8)

| Field | Before | After |
|---|---|---|
| description | null | "Conception, administration et protection des infrastructures informatiques. Informations descriptives issues du site officiel, relevées le 12/12/2026, sans année universitaire confirmée. Modules et débouchés indicatifs et non exhaustifs ; ouverture de la cohorte à confirmer." |
| key_modules | null | ["Réseaux", "systèmes", "audit de sécurité", "cloud", "DevSecOps", "sécurité IoT"] |
| career_outcomes | null | ["Administration systèmes et réseaux", "analyse de cybersécurité", "audit", "sécurité cloud"] |

Evidence: `official_undated`; source https://iit.tn/reseaux-et-cybersecurite/; passages `SC-V3-008`.

Descriptive enrichment only; no confirmed cohort. Source arrays are indicative, not a study plan.

### IIT-LIC-IOT (ID 9)

| Field | Before | After |
|---|---|---|
| description | null | "Conception de dispositifs connectés et de systèmes embarqués. Informations descriptives issues du site officiel, relevées le 12/12/2026, sans année universitaire confirmée. Modules et débouchés indicatifs et non exhaustifs ; ouverture de la cohorte à confirmer." |
| key_modules | null | ["Électronique", "traitement du signal", "RTOS", "réseaux industriels", "SoC", "sécurité IoT", "IA embarquée"] |
| career_outcomes | null | ["Développement firmware", "ingénierie IoT", "automatisation", "Edge AI"] |

Evidence: `official_undated`; source https://iit.tn/systemes-embarques-internet-des-objets-iot/; passages `SC-V3-009`.

Descriptive enrichment only; no confirmed cohort. Source arrays are indicative, not a study plan.

### IIT-LIC-BD (ID 10)

| Field | Before | After |
|---|---|---|
| description | null | "La page décrit un parcours Big Data et IA consacré à la valorisation des données. Informations descriptives issues du site officiel, relevées le 12/12/2026, sans année universitaire confirmée. Modules et débouchés indicatifs et non exhaustifs ; ouverture de la cohorte à confirmer." |
| key_modules | null | ["Python", "data engineering", "apprentissage automatique", "deep learning", "vision", "BI", "MLOps"] |
| career_outcomes | null | ["Data analyst", "data scientist", "data engineer", "ingénierie IA"] |

Evidence: `official_undated`; source https://iit.tn/big-data-et-analyse-de-donnees/; passages `SC-V3-010`.

Descriptive enrichment only; no confirmed cohort. Source arrays are indicative, not a study plan.

### IIT-LIC-SEER (ID 11)

| Field | Before | After |
|---|---|---|
| description | null | "Conception des réseaux électriques intelligents et intégration des énergies renouvelables. Informations descriptives issues du site officiel, relevées le 12/12/2026, sans année universitaire confirmée. Modules et débouchés indicatifs et non exhaustifs ; ouverture de la cohorte à confirmer." |
| key_modules | null | ["Smart grids", "photovoltaïque", "éolien", "stockage", "automates", "SCADA", "IoT", "IA appliquée à l’énergie"] |

Evidence: `official_undated`; source https://iit.tn/licence-en-systemes-electriques-intelligents-energies-renouvelables/; passages `SC-V3-011`.

Descriptive enrichment only; no confirmed cohort. Source arrays are indicative, not a study plan.

### IIT-LIC-MECA (ID 12)

| Field | Before | After |
|---|---|---|
| description | null | "Association de mécanique, électronique, informatique industrielle et IA pour les systèmes intelligents. Informations descriptives issues du site officiel, relevées le 12/12/2026, sans année universitaire confirmée. Modules et débouchés indicatifs et non exhaustifs ; ouverture de la cohorte à confirmer." |
| key_modules | null | ["Mécanique", "électronique", "programmation industrielle", "IA"] |
| career_outcomes | null | ["Robotique", "industrie automobile", "aéronautique", "énergie"] |

Evidence: `official_undated`; source https://iit.tn/licence-en-mecatronique-systemes-intelligents/; passages `SC-V3-012`.

Descriptive enrichment only; no confirmed cohort. Source arrays are indicative, not a study plan. Full official page retrieved during plan review; earlier retrieval limitation resolved.

### IIT-LIC-MSI (ID 13)

| Field | Before | After |
|---|---|---|
| description | null | "Gestion et amélioration des systèmes industriels. Informations descriptives issues du site officiel, relevées le 12/12/2026, sans année universitaire confirmée. Modules et débouchés indicatifs et non exhaustifs ; ouverture de la cohorte à confirmer." |
| key_modules | null | ["Lean manufacturing", "management de projet", "qualité et sécurité", "chaîne logistique", "maintenance"] |

Evidence: `official_undated`; source https://iit.tn/licences/licence-en-management-des-systemes-industriels/; passages `SC-V3-013`.

Descriptive enrichment only; no confirmed cohort. Source arrays are indicative, not a study plan.

### ISB-LN-DA (ID 17)

| Field | Before | After |
|---|---|---|
| description | null | "Formation juridique centrée sur les besoins des entreprises. Informations descriptives issues du site officiel, relevées le 12/12/2026, sans année universitaire confirmée. Modules et débouchés indicatifs et non exhaustifs ; ouverture de la cohorte à confirmer." |
| key_modules | null | ["Droit commercial", "fiscalité", "droit des sociétés", "droit bancaire"] |
| source_url | "https://isb.tn/droit-des-affaires/" | "https://isb.tn/droit-des-affaires-2/" |

Evidence: `official_undated`; source https://isb.tn/droit-des-affaires-2/; passages `SC-V3-016`.

Descriptive enrichment only; no confirmed cohort. Source arrays are indicative, not a study plan.

### ISB-LN-BE (ID 18)

| Field | Before | After |
|---|---|---|
| description | null | "Analyse économique et stratégie de l’entreprise. Informations descriptives issues du site officiel, relevées le 12/12/2026, sans année universitaire confirmée. Modules et débouchés indicatifs et non exhaustifs ; ouverture de la cohorte à confirmer." |
| key_modules | null | ["Micro/macroéconomie", "statistiques", "économétrie", "économie internationale", "stratégie"] |
| source_url | "https://isb.tn/business-economics/" | "https://isb.tn/business-economics-2/" |

Evidence: `official_undated`; source https://isb.tn/business-economics-2/; passages `SC-V3-017`.

Descriptive enrichment only; no confirmed cohort. Source arrays are indicative, not a study plan.

### ISB-LBA (ID 25)

| Field | Before | After |
|---|---|---|
| description | null | "Formation anglophone généraliste en gestion, finance et stratégie. Informations descriptives issues du site officiel, relevées le 12/12/2026, sans année universitaire confirmée. Modules et débouchés indicatifs et non exhaustifs ; ouverture de la cohorte à confirmer." |
| key_modules | null | ["Comptabilité", "finance", "marketing", "systèmes d’information", "gestion de projet", "entrepreneuriat"] |
| career_outcomes | null | ["Gestion", "conseil", "opérations", "entrepreneuriat"] |
| source_url | "https://isb.tn/programme-lba/" | "https://isb.tn/program-lba/" |

Evidence: `official_undated`; source https://isb.tn/program-lba/; passages `SC-V3-023`.

Descriptive enrichment only; no confirmed cohort. Source arrays are indicative, not a study plan.

### ISB-MP-DM (ID 26)

| Field | Before | After |
|---|---|---|
| description | null | "Formation aux outils et stratégies du marketing numérique. Informations descriptives issues du site officiel, relevées le 12/12/2026, sans année universitaire confirmée. Modules et débouchés indicatifs et non exhaustifs ; ouverture de la cohorte à confirmer." |
| key_modules | null | ["CRM", "référencement", "web analytics", "marketing automation", "UX/UI", "e-commerce", "data mining"] |
| career_outcomes | null | ["Stratégie digitale", "CRM", "SEO/SEA", "e-commerce", "social media"] |
| source_url | "https://isb.tn/digital-marketing/" | "https://isb.tn/mmd/" |

Evidence: `official_undated`; source https://isb.tn/mmd/; passages `SC-V3-026`.

Descriptive enrichment only; no confirmed cohort. Source arrays are indicative, not a study plan.

### ISB-MP-FEIF (ID 27)

| Field | Before | After |
|---|---|---|
| description | null | "Finance d’entreprise, évaluation et ingénierie financière. Informations descriptives issues du site officiel, relevées le 12/12/2026, sans année universitaire confirmée. Modules et débouchés indicatifs et non exhaustifs ; ouverture de la cohorte à confirmer." |
| source_url | "https://isb.tn/finance-dentreprise-et-ingenierie-financiere/" | "https://isb.tn/program-minf/" |

Evidence: `official_undated`; source https://isb.tn/program-minf/; passages `SC-V3-027`.

Descriptive enrichment only; no confirmed cohort. Source arrays are indicative, not a study plan. Generic parent description only; finance digitale option and cohort remain deferred.

### ISB-MP-FI (ID 28)

| Field | Before | After |
|---|---|---|
| description | null | "Techniques financières conformes aux principes de finance islamique. Informations descriptives issues du site officiel, relevées le 12/12/2026, sans année universitaire confirmée. Modules et débouchés indicatifs et non exhaustifs ; ouverture de la cohorte à confirmer." |
| key_modules | null | ["Gouvernance", "normes comptables islamiques", "contrats", "audit", "gestion des risques"] |

Evidence: `official_undated`; source https://isb.tn/finance-islamique/; passages `SC-V3-028`.

Descriptive enrichment only; no confirmed cohort. Source arrays are indicative, not a study plan.

### ISB-MP-MDRC (ID 29)

| Field | Before | After |
|---|---|---|
| description | null | "Gestion des canaux de distribution et de la relation commerciale. Informations descriptives issues du site officiel, relevées le 12/12/2026, sans année universitaire confirmée. Modules et débouchés indicatifs et non exhaustifs ; ouverture de la cohorte à confirmer." |
| key_modules | null | ["Merchandising", "marketing stratégique", "CRM", "négociation", "marketing multicanal"] |

Evidence: `official_undated`; source https://isb.tn/marketing-distribution-et-relation-client/; passages `SC-V3-029`.

Descriptive enrichment only; no confirmed cohort. Source arrays are indicative, not a study plan.

### ISB-MP-MMPA (ID 30)

| Field | Before | After |
|---|---|---|
| description | null | "Gestion et commercialisation des produits alimentaires, intégrant transformation numérique et export. Informations descriptives issues du site officiel, relevées le 12/12/2026, sans année universitaire confirmée. Modules et débouchés indicatifs et non exhaustifs ; ouverture de la cohorte à confirmer." |
| key_modules | null | ["Marketing agroalimentaire", "ERP/CRM", "études de marché", "emballage", "étiquetage", "gestion de projet"] |

Evidence: `official_undated`; source https://isb.tn/management-et-marketing-des-produits-agroalimentaires/; passages `SC-V3-030`.

Descriptive enrichment only; no confirmed cohort. Source arrays are indicative, not a study plan.

### ISB-MBA (ID 31)

| Field | Before | After |
|---|---|---|
| description | null | "Formation de management axée sur la stratégie, la prise de décision et l’usage professionnel de l’IA. Informations descriptives issues du site officiel, relevées le 12/12/2026, sans année universitaire confirmée. Modules et débouchés indicatifs et non exhaustifs ; ouverture de la cohorte à confirmer." |
| key_modules | null | ["Finance", "supply chain", "systèmes d’information", "stratégie", "gestion de projet", "leadership", "BI", "stage"] |
| career_outcomes | null | ["Direction", "gestion financière", "RH", "systèmes d’information"] |

Evidence: `official_undated`; source https://isb.tn/program-mba/; passages `SC-V3-031`.

Descriptive enrichment only; no confirmed cohort. Source arrays are indicative, not a study plan.

## Programmes held entirely

| Programme | Stable ID | Reason |
|---|---:|---|
| IIT-MAST | 14 | Demonstration text; availability unconfirmed. |
| IIT-ARCH | 15 | No verified descriptive enrichment; existing duration inferred from fee years. |
| ISB-LN-DROIT | 16 | Droit prive mapping to generic Droit is unconfirmed. |
| ISB-LN-IEF | 19 | No new programme-specific descriptive evidence. |
| ISB-LN-ETL | 20 | Possible overlap with TL; copied Business Economics content. |
| ISB-LN-TL | 21 | Possible overlap with ETL; copied Business Economics content. |
| ISB-LN-COMPTA | 22 | Common management parent/specialization structure unresolved. |
| ISB-LN-FIN | 23 | Common management parent/specialization structure unresolved. |
| ISB-LN-RH | 24 | Common management parent/specialization structure unresolved. |

## Admission proposals held for separate academic approval

These source claims are not executable patches. Existing admission rows, source URLs and accepted backgrounds remain unchanged. Canonical vocabulary and cohort applicability require academic review.

### IIT-PREPA

Source: https://iit.tn/prepa/

```json
{
  "admission": "Bac mathématiques, sciences expérimentales, informatique ou technique"
}
```

### IIT-MAST

Source: https://iit.tn/mastere/

```json
{
  "admission": "Licence"
}
```

### ISB-LBA

Source: https://isb.tn/program-lba/

```json
{
  "admission": "Bac, bons résultats en anglais et mathématiques, commission"
}
```

### ISB-LN-BE

Source: https://isb.tn/business-economics-2/

```json
{
  "admission": "Bac économie-gestion, mathématiques ou sciences expérimentales"
}
```

### ISB-LN-DROIT

Source: https://isb.tn/droit-prive-2/

```json
{
  "admission": "Bac sciences expérimentales, mathématiques, technique, économie-gestion, lettres ou informatique"
}
```

### ISB-MBA

Source: https://isb.tn/program-mba/

```json
{
  "admission": "Licence ou maîtrise en gestion/ingénierie, ou équivalent; français et anglais; entretien et comité",
  "required_documents": [
    "CV détaillé",
    "Relevé de notes",
    "Diplômes",
    "Expériences, références et stages, autres pièces utiles"
  ]
}
```

### ISB-MP-DM

Source: https://isb.tn/mmd/

```json
{
  "admission": "Licence ou maîtrise en gestion/ingénierie ou équivalent; français et anglais; entretien et comité",
  "required_documents": [
    "CV détaillé",
    "Relevé de notes",
    "Diplômes",
    "Expériences, références et stages, autres pièces utiles"
  ]
}
```

### ISB-MP-FEIF

Source: https://isb.tn/program-minf/

```json
{
  "admission": "Licence ou maîtrise en gestion, finance, comptabilité ou équivalent (résultat indexé officiel)"
}
```

IIT engineering document and procedure proposals are also retained verbatim in the manifest registration passages. The official procedure retrieved during plan review explicitly mentions dossier, interview and test; retain all three existing steps.

## Other academic claims held

Every entry below remains review-only, including values that corroborate existing data. None supplies a confirmed academic year.

- `IIT-PREPA`: {"duration_years": 2}
- `IIT-ING-GI`: {"specializations": ["GLID – Génie Logiciel et Informatique Décisionnelle", "ARSI – Administration Réseau et Sécurité Informatique", "SDIA – Science des Données et Intelligence Artificielle"]}
- `ISB-LBA`: {"duration_years": 3, "credits": 180, "language": "en", "start_month": 9, "deadline_display": "15 septembre (année non précisée)"}
- `ISB-LN-BE`: {"credits": 180, "language": "fr", "deadline_display": "15 septembre (année non précisée)"}
- `ISB-LN-DROIT`: {"credits": 180, "language": "fr", "deadline_display": "15 septembre (année non précisée)"}
- `ISB-LN-DA`: {"credits": 180, "language": "fr", "deadline_display": "15 septembre (année non précisée)"}
- `ISB-MBA`: {"duration_years": 2, "credits": 120, "language": "en", "start_month": 10, "deadline_display": "1 octobre (année non précisée)"}
- `ISB-MP-DM`: {"duration_years": 2, "credits": 120, "language": "fr", "start_month": 10, "deadline_display": "1 octobre (année non précisée)"}
- `ISB-MP-FEIF`: {"credits": 120, "language": "fr", "deadline_display": "16 septembre (année non précisée)"}

## Future programme reconciliation

- Licence en Business Intelligence (https://isb.tn/business-intelligence/): Absent du catalogue Neon; confirmer le code et le détail des langues.
- Licence nationale en gestion – tronc commun (https://isb.tn/lng/): Les six parcours figurent sur https://isb.tn/licences-program/. Clarifier niveau parent/parcours dans le modèle de données.
- Logistique et production (https://isb.tn/logistique-et-production/): Parcours gestion, distinct de l’intitulé économie transport/logistique; code à valider.
- Management (https://isb.tn/management/): Parcours de gestion absent comme entrée distincte de Neon.
- Marketing (https://isb.tn/marketing/): Parcours de gestion absent comme entrée distincte de Neon.
- Mastère professionnel en comptabilité (https://isb.tn/program-mpc/): No stable code; review required.
- Master Marketing Digital EN (https://isb.tn/mmd-en/): Menu : MSc Digital Marketing; page : Master Marketing Digital. Confirmer titre officiel et code.
- MSc Finance – finance digitale (https://isb.tn/program-msf/): Menu annonce ENG; métadonnées complètes à contrôler.

The five additional discovery cases remain in the fingerprinted discoveries source. No codes are allocated and no programmes are created.

## Fee discrepancies held

```json
[
  {
    "record_index": 4,
    "programme": "Cycle ingénieur informatique anglophone",
    "variant": "Foreign students",
    "year_of_study": 2,
    "source_page": 1,
    "plan": "semester",
    "status": "amount_conflict",
    "tuition": "2455",
    "installment_sum": "22455.0"
  },
  {
    "record_index": 26,
    "programme": "Génie civil",
    "variant": "Standard",
    "year_of_study": 1,
    "source_page": 5,
    "plan": "semester",
    "status": "dates_to_confirm",
    "tuition": "5000",
    "installment_sum": "5000"
  },
  {
    "record_index": 27,
    "programme": "Génie civil",
    "variant": "Standard",
    "year_of_study": 2,
    "source_page": 5,
    "plan": "semester",
    "status": "dates_to_confirm",
    "tuition": "5290",
    "installment_sum": "5290"
  },
  {
    "record_index": 28,
    "programme": "Génie civil",
    "variant": "Standard",
    "year_of_study": 3,
    "source_page": 5,
    "plan": "semester",
    "status": "dates_to_confirm",
    "tuition": "5594.5",
    "installment_sum": "5594.5"
  }
]
```

No detailed fees or automatic corrections enter the current tariff table. Future design recommendations and operating instructions are in [catalogue-enrichment.md](catalogue-enrichment.md).
