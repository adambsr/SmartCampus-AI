# SA-65 / SA-66 — Outils catalogue et orientation personnalisée

## Objectif

- **SA-65** : permettre à l'agent de consulter les formations, les conditions d'admission et
  les tarifs publiés, sans rien inventer.
- **SA-66** : demander le profil du candidat (niveau, parcours, intérêts, objectifs), le comparer
  aux prérequis officiels et proposer des formations expliquées ; poser des questions si le
  profil est incomplet.

Architecture hybride de [SA-61](sa61-architecture-agentique.md) : le LLM choisit l'outil et
explique le résultat ; le backend applique des règles fixes. Les outils sont en lecture seule,
sans LLM à l'intérieur, et ne font aucune écriture.

## Utilisation (pour la boucle SA-62)

```python
from app.services.catalog_tools import TOOLS, run_tool

tools_for_model = [tool.json_schema() for tool in TOOLS.values()]   # format Ollama / LangChain
result = run_tool(conn, "recommend_programs", {"profile": {"current_level": "bac", "bac_section": "Math",
                                                           "field_of_interest": "informatique"}})
```

`run_tool` valide les arguments du modèle (Pydantic, champs inconnus refusés) et transforme les
erreurs attendues en résultats : outil inconnu (`UNKNOWN_TOOL`), arguments invalides
(`INVALID_ARGUMENTS`), formation inconnue (`PROGRAM_NOT_FOUND`). SA-62/67 pourront filtrer
`TOOLS` selon la configuration des outils autorisés.

## Format du résultat (`ToolResult`)

| Champ | Contenu |
|---|---|
| `tool` | nom de l'outil |
| `status` | `ok`, `clarification_needed`, `insufficient_evidence`, `error` (sous-ensemble du contrat SA-61) |
| `message` | phrase courte en français, fiable pour la réponse |
| `data` | données du catalogue (montants et moyennes en texte, valeur exacte) |
| `sources` | `kind = catalogue`, libellé, code formation, URL officielle |
| `questions` | questions à poser quand le profil est incomplet |
| `error_code` | code stable en cas d'erreur |

## Outils

| Outil | Arguments | Remarques |
|---|---|---|
| `search_programs` | `institution?`, `level?`, `field?`, `query?`, `limit` ≤ 20 | `insufficient_evidence` si rien ne correspond |
| `get_program` | `program_code` | description, modules, débouchés, spécialisations, passerelles |
| `get_admission_requirements` | `program_code` | niveau d'entrée, étapes, parcours acceptés ; **pas de dates de campagne** |
| `check_eligibility` | `program_code`, `background_kind`, `value` | listé / non listé / liste non publiée (`insufficient_evidence`) |
| `get_tariffs` | `program_code`, `academic_year?` | précise si les tarifs sont confirmés ; aucun tarif → `insufficient_evidence` |
| `recommend_programs` | `profile`, `max_results` ≤ 10 | SA-66, voir ci-dessous |

Les dates de campagne ne sont pas exposées : la base ne contient que des campagnes de
démonstration et les dates officielles ne sont pas publiées.

## SA-66 : règles de recommandation

1. **Profil** (`CandidateProfile`) : `current_level` (terminale, bac, prepa, licence, master,
   autre), `bac_section`, `bac_average`, `prepa_track`, `licence_specialty`,
   `field_of_interest`, `goals`, `institution`, `student_category`. Rien n'est deviné.
2. **Questions** : niveau absent ; section du bac (terminale/bac), filière de prépa ou spécialité
   de licence manquante ; ni intérêt ni objectif ; niveau « autre ». Le résultat est alors
   `clarification_needed` avec les questions, sans consulter la base.
3. **Accès** : le niveau d'entrée doit correspondre (terminale/bac → bac ; prépa → bac+2 ;
   licence → bac+2 ou licence ; master → licence ou master). Si la formation publie une liste de
   parcours acceptés, le parcours du candidat doit y figurer (« listed »). Sans liste publiée :
   « to_confirm » (à confirmer auprès du service des admissions). Une moyenne inférieure à la
   moyenne minimale publiée exclut la formation.
4. **Intérêts** : mots des intérêts et objectifs retrouvés dans le nom, le domaine, les modules,
   les débouchés et la description officielle, pondérés par leur rareté dans le catalogue ;
   les mots génériques (« devenir », « ingénieur »…) ne comptent pas. Seuil 0,2.
5. **Classement** : 0,6 × intérêt + 0,4 × (parcours listé). Au plus `max_results` formations.
   Chaque recommandation donne ses raisons, les étapes de sélection, l'état des tarifs et les
   passerelles (« mène ensuite vers »). Le message rappelle que c'est indicatif, pas une décision.
6. Aucune formation accessible → `insufficient_evidence`.

## Tests

`backend/tests/test_catalog_tools.py` : schémas des outils, erreurs sûres et questions sans base ;
outils et recommandations sur un petit catalogue **fictif** (codes `TEST-…`) dans une transaction
annulée sur une base locale (`DOCUMENTS_TEST_DATABASE_URL`, jamais Neon). Aucune migration.
