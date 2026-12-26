# SA-78 — Banque de questions et critères d’évaluation

## Contrat SA-79 et SA-80

Chaque question appartient à une formation existante du catalogue (`program.code` dans l’API, `program.id` en base). Le niveau de difficulté est `beginner`, `intermediate` ou `advanced`. Le contenu peut être rédigé dans la langue retenue pour la formation.

| Champ | Contrat |
| --- | --- |
| `question_id` | UUID stable attribué par le serveur. La formation reste fixe. |
| `version` | Entier à partir de 1. Chaque révision ajoute une ligne. |
| `prompt` | Énoncé présenté au candidat. |
| `answer.type` | `single_choice` ou `free_text`. |
| `answer.options` | Pour un QCM, liste ordonnée des choix `{id, text}`. Le candidat répond par l’identifiant du choix. |
| `answer.correct_option_id` | Identifiant exact du bon choix, réservé à la notation. |
| `answer.reference_answer` | Texte de référence pour une réponse libre, réservé à la notation. |
| `criteria` | Critères `{code, competency_code, description, max_points}`. Les codes de critères sont uniques dans une version. Plusieurs critères peuvent viser la même compétence. |
| `max_points` | Somme des points maximaux des critères, calculée côté serveur. |

**SA-79.** Le service Python `app.services.interview_questions.list_questions(conn, program_code=..., difficulty=...)` donne les versions courantes. Choisir une question de la formation retenue et persister la paire `(question_id, version)` sur le tour, puis envoyer uniquement `question.for_candidate()`. La projection contient le type de réponse et les choix affichables, si présents. La clé étrangère du futur tour peut viser `interview_question_version(question_id, version)`.

**SA-80.** Appeler `get_question_version(conn, question_id, version)` avec la paire enregistrée sur le tour. Pour un QCM, comparer l’identifiant soumis à `correct_option_id` et attribuer les points du critère unique pour une réponse correcte, zéro pour une réponse incorrecte. Pour une réponse libre, utiliser la réponse de référence et les descriptions pour attribuer des points par critère, de zéro à `max_points` du critère. Les mêmes codes de compétence peuvent servir à regrouper les critères du rapport. Les scores, états non évaluables et décisions appartiennent à SA-80. La version de la question identifie aussi la version de son barème.

## API administrative

Routes sous `/api/v1/admin/interview-questions`, réservées aux administrateurs.

| Méthode et chemin | Effet |
| --- | --- |
| `GET /` | Liste paginée des versions courantes. Filtres `program_code` et `difficulty`, paramètres `limit` et `offset`. |
| `POST /` | Crée une question et sa version 1 avec `program_code`, `prompt`, `difficulty`, `answer` et `criteria`. |
| `GET /{question_id}` | Charge la version courante ou la version exacte passée dans `?version=N`. |
| `POST /{question_id}/versions` | Ajoute une version avec le contenu complet et `base_version`. Une version de base périmée renvoie `409 QUESTION_VERSION_CONFLICT`. |

Exemple de corps de création pour un QCM d’informatique. Utiliser un code de formation présent dans le catalogue.

```json
{
  "program_code": "IIT-LIC-GLSI",
  "prompt": "Quelle structure restitue en premier le dernier élément ajouté ?",
  "difficulty": "beginner",
  "answer": {
    "type": "single_choice",
    "options": [
      {"id": "stack", "text": "Une pile"},
      {"id": "queue", "text": "Une file"}
    ],
    "correct_option_id": "stack"
  },
  "criteria": [
    {
      "code": "lifo",
      "competency_code": "data_structures",
      "description": "Associer le comportement LIFO à une pile.",
      "max_points": 2
    }
  ]
}
```

Pour une réponse libre, utiliser par exemple `"answer": {"type": "free_text", "reference_answer": "Une pile suit l’ordre LIFO, une file suit l’ordre FIFO."}`, avec des critères décrivant les éléments attendus.

## Migration

La révision proposée `0020_interview_question_bank` suit `0019_agent_action_confirmation`. Elle crée `interview_question` et `interview_question_version`. Les entrées sont créées avec l’API administrative. Les exemples servent de données d’intégration. Coordonner l’ordre des révisions SA-67/79/80 avant le déploiement.

## Vérification

Les neuf tests SA-78 ont réussi, dont le parcours de création et de révision sur PostgreSQL 17 avec pgvector dans un conteneur jetable. Ils vérifient les autorisations administratives, la conservation des barèmes historiques, les filtres de sélection, la projection candidat et le rejet d’une révision concurrente périmée.
