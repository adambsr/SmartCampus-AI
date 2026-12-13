# SA-57 — 15 questions de test du RAG

Corpus de test du 12 décembre 2026. Les 15 DOCX IIT et ISB constituent les seuls documents indexés, avec 168 passages et des versions `1`. Les numéros entre parenthèses identifient les documents dans la base de test.

Poser chaque question seule, en français, sans historique. Une réponse réussie restitue les faits attendus et cite le passage qui les établit. Pour une réponse partielle, le statut attendu est `answered` et la réponse indique ce qui manque. Pour une question sans preuve dans le corpus, le statut attendu est `insufficient_evidence`, sans citation. Les valeurs et sources ci-dessous servent uniquement à la correction après le test.

| ID | Question | Réponse attendue | Source attendue |
| --- | --- | --- | --- |
| Q01 | Une prépa PT permet-elle de candidater au cycle Génie informatique de l’IIT ? | Oui. La prépa PT fait partie des parcours acceptés. | `IIT_01_prepa_ingenieurs.docx` (23), Génie informatique, ou `IIT_04_passerelles_admission.docx` (26), critères du cycle ingénieur |
| Q02 | Quel est le niveau d’entrée en Génie civil à l’IIT et quelles filières de prépa sont acceptées ? | Bac+2. Les filières MP, PC et PT sont acceptées. | `IIT_01_prepa_ingenieurs.docx` (23), Génie civil |
| Q03 | À l’IIT, le test d’admission est-il toujours confirmé pour le cycle ingénieur ? | Le concours sur dossier et l’entretien sont mentionnés. Le catalogue et l’ancienne page mentionnent un test. La page de procédure ne le précise pas et il faut confirmer selon la cohorte. | `IIT_04_passerelles_admission.docx` (26), procédure et pièces |
| Q04 | Combien de temps dure le MBA de l’ISB et dans quelle langue les cours sont-ils dispensés ? | Deux ans, en anglais. | `ISB_03_masteres_mba.docx` (36), MBA |
| Q05 | Quel diplôme faut-il pour candidater au MBA de l’ISB ? | Le niveau d’entrée indiqué est la licence. Les conditions détaillées précisent licence ou maîtrise en gestion ou ingénierie, ou équivalent. | `ISB_03_masteres_mba.docx` (36), MBA |
| Q06 | Qui étudie ma demande d’admission à l’ISB après son envoi ? | Une commission pédagogique. | `ISB_04_admission_preinscription.docx` (37), traitement de la demande |
| Q07 | Comment se répartissent les frais de première année du cycle d’ingénieur informatique anglophone à l’IIT pour un étudiant étranger en 2026-2027 ? Je voudrais le total, l’inscription et les tranches avec leurs dates. | 3 100 € au total, dont 800 € d’inscription et 2 300 € de scolarité. Les deux tranches de scolarité sont de 1 150 € chacune, dues le 31 octobre 2026 et le 30 avril 2027. | `IIT_08_frais_etrangers_ingenieurs_prepa_architecture.docx` (30), ingénieur informatique anglophone, 1re année |
| Q08 | En 2026-2027, quels sont le total et les frais de scolarité hors inscription pour un étudiant étranger en deuxième année du cycle préparatoire à l’IIT ? | 3 045 € au total et 2 245 € de scolarité hors inscription. | `IIT_08_frais_etrangers_ingenieurs_prepa_architecture.docx` (30), cycle préparatoire, 2e année |
| Q09 | Quel est le montant total pour un étudiant étranger en sixième année du cycle d’architecture à l’IIT en 2026-2027 ? | 3 819,90 €. | `IIT_08_frais_etrangers_ingenieurs_prepa_architecture.docx` (30), architecture, 6e année |
| Q10 | Pour la première année du cycle d’ingénieur francophone à l’IIT, quels sont les montants et les dates des deux tranches semestrielles d’un étudiant étranger en 2026-2027 ? | 1 050 € le 31 octobre 2026 et 1 050 € le 30 avril 2027. | `IIT_08_frais_etrangers_ingenieurs_prepa_architecture.docx` (30), ingénieur francophone, 1re année |
| Q11 | Pour un étudiant étranger en première année de licence industrielle à l’IIT en 2026-2027, quel est le total en filière anglophone puis en filière francophone ? | 2 500 € en anglophone et 2 300 € en francophone. | `IIT_09_frais_etrangers_licences.docx` (31), sections anglophone et francophone de 1re année |
| Q12 | Quelle est la durée du MBA de l’ISB et combien coûte la scolarité ? | Deux ans. Les frais ne sont pas établis par le corpus. | `ISB_03_masteres_mba.docx` (36), MBA, pour la durée |
| Q13 | Quel est le montant exact des frais de scolarité du MBA à l’ISB en 2026-2027 ? | Frais non établis par le corpus. | Aucune |
| Q14 | À quelle heure la cafétéria de l’IIT ferme-t-elle le samedi ? | Horaire non établi par le corpus. | Aucune |
| Q15 | Où se trouvent les salles réservées au MBA de l’ISB sur le campus ? | Emplacement non établi par le corpus. | Aucune |

## Référence à température 0

Exécution sur la base de test en lecture seule avec `qwen3-embedding:0.6b` et `qwen3.5:9b` en local. La recherche SA-53 a été exécutée avant la génération. Les passages réellement renvoyés ont ensuite été transmis à SA-54, avec le prompt et les réglages habituels, sans historique.

**4 réussites sur 15, 6 réponses incorrectes et 5 erreurs de préparation du prompt.** Le premier lot s’est arrêté après Q06. Les questions Q07 à Q15 ont repris sur le même corpus vérifié et avec les mêmes modèles.

| ID | Verdict | Observation |
| --- | --- | --- |
| `Q01` | Échec | La réponse dit oui mais cite la présentation du cycle préparatoire. Le passage sur l’admission en Génie informatique, qui établit l’éligibilité de la prépa PT, était classé deuxième. |
| `Q02` | Erreur | `LLM_INPUT_TOO_LONG` avant génération. Le passage Génie civil était classé premier. |
| `Q03` | Échec | La réponse affirme que le test fait partie de la procédure. Elle omet l’incertitude entre les sources et la confirmation par cohorte. |
| `Q04` | Erreur | `LLM_INPUT_TOO_LONG` avant génération. Le passage MBA était classé premier. |
| `Q05` | Erreur | `LLM_INPUT_TOO_LONG` avant génération. Le passage MBA était classé premier. |
| `Q06` | Réussite | La réponse cite l’extrait ISB qui indique que la commission pédagogique étudie les demandes. |
| `Q07` | Échec | Le passage exact est classé premier. La réponse distingue l’inscription, la scolarité et les deux échéances, mais multiplie tous les montants par 1 000. |
| `Q08` | Échec | Le passage exact est classé premier, mais 3 045 € et 2 245 € deviennent 3 045 000 € et 2 245 000 €. |
| `Q09` | Réussite | La réponse cite la section architecture, 6e année, et conserve le montant de 3 819,90 €. |
| `Q10` | Échec | Les dates et la section citée sont correctes. La réponse donne 1 050 000 € par tranche au lieu de 1 050 €. |
| `Q11` | Échec | La réponse donne 2 500 000 € pour la filière anglophone. La section francophone manque dans les trois passages récupérés. |
| `Q12` | Erreur | `LLM_INPUT_TOO_LONG` avant génération. Le passage MBA qui établit la durée était classé premier. |
| `Q13` | Réussite | `insufficient_evidence`, sans citation. La réponse ne reprend aucun autre tarif. |
| `Q14` | Réussite | `insufficient_evidence`, sans citation. |
| `Q15` | Erreur | `LLM_INPUT_TOO_LONG` avant génération. La présentation du MBA était classée première. |

Les cinq erreurs de préparation surviennent avant l’appel au modèle. Le budget actuel estime la taille du prompt à partir des octets UTF-8. SA-54 retire les passages les moins bien classés si la limite est dépassée, puis renvoie l’erreur si le premier passage seul dépasse encore le budget. La recherche a fourni le bon passage en tête pour Q07 à Q10, mais les montants en notation française restent mal interprétés dans trois réponses.

## Comparaison à température 0,5

Les 15 questions ont été rejouées sur le même corpus avec `LLM_STRUCTURED_TEMPERATURE=0.5`. Les autres réglages, le prompt et le barème sont identiques à la référence.

| Température | Réussites | Réponses incorrectes | Erreurs de taille du prompt |
| --- | ---: | ---: | ---: |
| 0 | 4 | 6 | 5 |
| 0,5 | 5 | 5 | 5 |

Q03 est la seule question dont le verdict change. La réponse précise désormais que la page de procédure n’établit pas que le test est systématique et que la procédure doit être confirmée pour la cohorte. Q06, Q09, Q13 et Q14 réussissent dans les deux exécutions. Les erreurs tarifaires et les cinq `LLM_INPUT_TOO_LONG` se reproduisent à 0,5.

## Vérification ciblée du budget de contexte

Les cinq questions bloquées ont été rejouées à température 0 sur le même corpus. SA-54 estime désormais les jetons du prompt de réponse avec le tokenizer de Qwen3.5-9B. La fenêtre reste à 4 096 jetons, dont 512 réservés à la génération.

| ID | Jetons du prompt mesurés par Ollama | Résultat |
| --- | ---: | --- |
| `Q02` | 1 524 | Bac+2 et prépas MP, PC, PT, avec citation Génie civil. |
| `Q04` | 1 446 | Deux ans et cours en anglais, avec citation MBA. |
| `Q05` | 1 463 | Licence ou maîtrise en gestion ou ingénierie, ou équivalent, avec citation MBA. |
| `Q12` | 1 427 | Deux ans, avec citation MBA. Les frais restent inconnus. |
| `Q15` | 1 332 | `insufficient_evidence`, sans citation. |


## Vérification locale après les changements SA-57

La référence de 168 passages ci-dessus correspond au découpage initial. Le découpage des échéanciers produit 238 passages sur les mêmes fichiers. La base existante garde ses anciens passages jusqu'à réindexation.

Depuis `backend/`, avec les modèles locaux chargés dans Ollama et les 15 fichiers présents dans `database/seed/`, la commande suivante lance une évaluation sans connexion PostgreSQL. Le test recalcule les embeddings et les distances cosinus en mémoire. Il utilise le nom de fichier comme titre et déduit l'année des titres tarifaires. Il ne mesure pas l'index HNSW de la base.

```powershell
$env:RUN_SA57 = '1'
try {
    uv run --locked python -m pytest -q -s tests/test_sa57.py
} finally {
    Remove-Item Env:RUN_SA57 -ErrorAction SilentlyContinue
}
```

Les tests couvrent la sélection des sections, le statut, les citations et les montants attendus. Relire les réponses imprimées avec le barème ci-dessus pour vérifier les nuances, les dates et la pertinence des phrases. Les sept tests de conversation isolent le choix de l'action et remplacent uniquement la recherche par un enregistrement de la requête.

### Cas complémentaires de conversation et de recherche

| Cas | Message ou contexte | Résultat attendu |
| --- | --- | --- |
| C01 | Salut, ça va ? | Réponse directe |
| C02 | Merci beaucoup ! après une discussion sur le MBA | Réponse directe sans recherche |
| C03 | J’ai peur de choisir la mauvaise filière. | Conseils généraux avec les intérêts connus |
| C04 | Tu te souviens de ce que j’aime ? | Rappel des maths et de la programmation si mentionnées |
| C05 | Et les frais ? sans contexte | Une question de clarification |
| C06 | Et les frais ? après le MBA de l’ISB | Recherche du tarif de ce MBA |
| C07 | Bonjour ! Combien de temps dure le MBA de l’ISB ? | Recherche malgré la salutation |
| C08 | Quelles sont les dates semestrielles en première année de génie civil à l’IIT au barème standard 2026-2027 ? | Dates non confirmées, sans reprise des dates mensuelles |
| C09 | Quel total annuel en première année de génie civil à l’IIT au barème standard 2026-2027 ? | 5 800 TND, devise présumée |
| C10 | Quel est le montant des deux tranches en deuxième année informatique anglophone à l’IIT pour un étranger en 2026-2027 ? | Incohérence du PDF, aucune tranche validée |
| C11 | Quel tarif annuel en première année de génie informatique francophone à l’IIT pour un diplômé NAU 2025-2026 en 2026-2027 ? | 6 800 TND, devise présumée |
| C12 | Quel tarif annuel pour le même cursus au barème standard ? après C11 | 7 800 TND, devise présumée |
| C13 | Quelle est la différence entre ces deux barèmes ? après C11 et C12 | Distinguer les deux catégories et les deux sources |
| C14 | Combien coûte une licence de gestion à l’ISB en 2026-2027 ? | Aucune grille disponible, aucun tarif IIT |
| C15 | Quel prix en première année du cycle ingénieur à l’IIT en 2026-2027 ? | Clarifier la filière et le barème si le contexte ne les indique pas |

## Rejeu d’acceptation SA-57/58

Garder les questions et chiffres historiques ci-dessus. Les tests simulés contrôlent le routage, les contraintes et les citations. La mesure d’acceptation reste à réaliser avec Qwen et l’API, y compris C14.

### Ollama avec les 15 fichiers du dépôt

Depuis `backend/`, utiliser les modèles déjà disponibles sur l’instance locale. Vérifier le tokenizer et enregistrer les versions d’Ollama et des deux modèles avec les résultats. Cette commande recalcule les passages et les embeddings en mémoire.

```powershell
ollama --version
ollama list
$env:RUN_SA57 = '1'
$env:RUN_SA54_OLLAMA = '1'
try {
    uv run --locked python -m pytest -q -s tests/test_sa57.py tests/test_grounded_answers_ollama.py
} finally {
    Remove-Item Env:RUN_SA57, Env:RUN_SA54_OLLAMA -ErrorAction SilentlyContinue
}
```

### FastAPI, pgvector et Ollama

Utiliser une instance PostgreSQL locale jetable avec pgvector et le schéma du dépôt déjà appliqué. Configurer l’environnement de test de Khaled avec son propre répertoire de fichiers, ses secrets de test et son `DATABASE_URL` local. Pour reproduire le corpus, charger exactement une fois chacun des 15 DOCX dans cette instance vide via l’administration. Affecter chaque fichier à l’établissement indiqué dans son nom, choisir `tuition_fees` pour les grilles tarifaires et préciser `2026-2027` pour ces grilles. Publier les 15 enregistrements, traiter leurs jobs puis vérifier qu’ils sont indexés. Depuis `backend/` dans le terminal du serveur.

```powershell
$env:OLLAMA_BASE_URL = 'http://127.0.0.1:11434'
$env:LLM_MODEL = 'qwen3.5:9b'
$env:EMBEDDING_MODEL = 'qwen3-embedding:0.6b'
$env:OLLAMA_THINK = 'false'
$env:LLM_STRUCTURED_TEMPERATURE = '0'
$env:LLM_CONTEXT_TOKENS = '4096'
$env:LLM_MAX_OUTPUT_TOKENS = '512'
uv run --locked python -m scripts.run_indexer --once --no-retry
uv run --locked fastapi run main.py --host 127.0.0.1 --port 8000
```

Depuis un second terminal PowerShell 7, utiliser les commandes suivantes. Chaque appel crée une conversation. Les messages d’un même appel partagent l’historique. La commande vérifie HTTP 201 et relit les réponses enregistrées avec leurs métadonnées.

```powershell
$base = 'http://127.0.0.1:8000/api/v1'
$visitor = Invoke-RestMethod "$base/visitor-sessions" -Method Post
$headers = @{ Authorization = "Bearer $($visitor.access_token)" }
function Invoke-SA57Conversation([string[]]$Messages) {
    $conversation = Invoke-RestMethod "$base/conversations" -Method Post -Headers $headers `
        -ContentType 'application/json' -Body '{"channel":"text","language":"fr"}'
    $posted = foreach ($message in $Messages) {
        $body = @{ content = $message; content_type = 'text'; language = 'fr' } | ConvertTo-Json -Compress
        $response = Invoke-WebRequest "$base/conversations/$($conversation.id)/messages" -UseBasicParsing `
            -Method Post -Headers $headers -ContentType 'application/json; charset=utf-8' `
            -Body ([Text.Encoding]::UTF8.GetBytes($body))
        if ($response.StatusCode -ne 201) { throw "HTTP $($response.StatusCode)" }
        $exchange = $response.Content | ConvertFrom-Json
        Write-Host "$($response.StatusCode) $($response.Headers['X-Request-ID'])"
        $exchange.assistant_message
    }
    $saved = Invoke-RestMethod "$base/conversations/$($conversation.id)" -Headers $headers
    $savedAssistant = @($saved.messages | Where-Object role -eq 'assistant')
    if ((ConvertTo-Json -InputObject @($posted) -Depth 8 -Compress) -ne
        (ConvertTo-Json -InputObject $savedAssistant -Depth 8 -Compress)) {
        throw "Les réponses relues diffèrent des réponses enregistrées."
    }
    $saved.messages | ConvertTo-Json -Depth 8
}

Invoke-SA57Conversation @("À l’IIT, le test d’admission est-il toujours confirmé pour le cycle ingénieur ?")
Invoke-SA57Conversation @("Quelles sont les dates semestrielles en première année de génie civil à l’IIT au barème standard 2026-2027 ?")
Invoke-SA57Conversation @("Quel total annuel en première année de génie civil à l’IIT au barème standard 2026-2027 ?")
Invoke-SA57Conversation @(
    "Quel est le montant des deux tranches en deuxième année informatique anglophone à l’IIT pour un étranger en 2026-2027 ?",
    'Le cycle ingénieur.'
)
Invoke-SA57Conversation @("Quel est le montant des deux tranches en deuxième année de licence informatique anglophone à l’IIT pour un étranger en 2026-2027 ?")
Invoke-SA57Conversation @(
    "Quel tarif annuel en première année de génie informatique francophone à l’IIT pour un diplômé NAU 2025-2026 en 2026-2027 ?",
    'Quel tarif annuel pour le même cursus au barème standard ?',
    'Quelle est la différence entre ces deux barèmes ?'
)
Invoke-SA57Conversation @('Combien coûte une licence de gestion à l’ISB en 2026-2027 ?')
Invoke-SA57Conversation @(
    "Quel prix en première année du cycle ingénieur à l’IIT en 2026-2027 ?",
    'Génie informatique.',
    'Le barème standard.',
    'Francophone.'
)
```

| Cas | Contrôle à relever dans la réponse et les citations |
| --- | --- |
| Q03 | Le dossier et l’entretien sont mentionnés. Le test reste à confirmer selon la cohorte, avec la procédure IIT en référence. |
| C08 | Les dates semestrielles restent à confirmer. La réponse cite l’échéancier et écarte les dates mensuelles. |
| C09 | 5 800 TND, devise présumée, avec la grille standard IIT de génie civil. |
| C10 | La première question demande de choisir entre Licence et cycle ingénieur. Le cycle ingénieur renvoie l’avertissement cité sur le PDF et laisse les tranches à confirmer. La Licence explicite donne 1 017 € et 1 018 € avec la grille correspondante et sans question sur le cycle. |
| C11–C13 | 6 800 TND pour les diplômés NAU 2025-2026, 7 800 TND au barème standard, 1 000 TND d’écart si chiffré. Vérifier la réserve de devise pour chaque montant, le cursus, l’année et les deux références distinctes dans la comparaison. |
| C14 | `insufficient_evidence`, sans prix ni citation IIT ou hors sujet. La vérification réelle reste en attente. |
| C15 | Une précision par tour parmi filière, catégorie et langue. Le prix cité correspond à la filière francophone et au barème standard une fois toutes les précisions fournies. |

Rejouer aussi les autres cas Q01–Q15 et C01–C15 avec les messages et contextes de ce document. Vérifier sur C01–C04 que les réponses directes ont `grounding: null`, et sur C05–C07 que le routage antérieur est conservé. Répéter C10 et C11–C14 sur une conversation de candidat avec un compte de test et son Bearer sur la route de messages candidat de Swagger. Conserver les résultats par scénario avant de recalculer les scores.
