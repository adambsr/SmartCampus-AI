# SA-57 — Résultats de l’optimisation du RAG

Les quinze questions françaises Q01–Q15 ont été conservées mot pour mot. La référence à température 0 compte **4 réussites sur 15**. Après modification, le contrôle via l’API visiteur compte **14 réussites sur 15**. La référence appelait la recherche puis le service de réponse. Le contrôle exerce également le routage et l’enregistrement par l’API. Cette comparaison mesure l’effet de l’ensemble des changements. [Référence historique](sa57-questions-rag.md)

## Protocole

- Les mêmes 15 DOCX IIT et ISB ont été utilisés avec Qwen3 Embedding 0.6B et Qwen3.5 9B à température 0. Les modèles et FastAPI tournent sur la machine locale. La recherche interroge pgvector sur la branche Neon de test.
- L’index a été reconstruit à partir des fichiers vérifiés par empreinte. Le découpage initial comptait 168 passages. Le nouveau en produit 238, en séparant les échéanciers lorsqu’un paragraphe tarifaire dépasse le budget.
- Une conversation neuve est utilisée pour chaque question indépendante. Les scénarios de suivi travaillent sur de vrais tours précédents. Les réponses sont relues via l’API. La reconstruction et les écritures de test sont annulées en fin d’exécution.
- Les résultats regroupent plusieurs exécutions. Q10 et Q11 ont été validés à partir des réponses et citations constatées. Leur premier verdict automatique utilisait des identifiants de documents erronés.
- Les cas C01–C15 ont été ajoutés après l’audit. Il n’existe aucune mesure de référence comparable pour ces cas.

## Changements et effets observés

| Changement | Effet observé |
| --- | --- |
| Budget mesuré avec le tokenizer Qwen lorsqu’il est disponible | Les cinq questions auparavant bloquées par LLM_INPUT_TOO_LONG ont produit une réponse via l’API. |
| Normalisation des montants avec Decimal avant génération, puis contrôle des montants et dates cités | Q07, Q08 et Q10 conservent les bonnes valeurs. La chaîne « 3 100,000 EUR » est présentée au modèle sous la forme « 3100 EUR ». Le document original conserve son format. |
| Sélection par établissement, année, catégorie et filière | Q11 cite les deux filières de première année. La recherche du tarif MBA reste dans le corpus ISB. |
| Séparation des échéanciers et conservation des réserves dans les extraits | C08 indique que les dates semestrielles sont non confirmées. C09, C11 et C12 montrent que la réserve sur la devise peut encore disparaître dans la réponse. |
| Activation de system.md et choix entre réponse directe, recherche et clarification | C01–C04 répondent sans recherche. C05 demande la formation et C06 utilise l’historique pour chercher le tarif MBA. |
| Gestion des réponses sans preuve et contrôle des citations | Q13–Q15 renvoient insufficient_evidence sans source. La vérification automatique porte sur les références, les montants reconnus et les dates complètes. |

[Découpage](sa45-chunking-embeddings.md) · [Recherche](sa53-semantic-retrieval.md) · [Génération](sa54-grounded-answers.md) · [Contrat API](sa55-grounded-answer-api.md)

## Questions identiques avant et après

| Cas | Question envoyée lors des deux évaluations | Avant, référence SA-57 | Après, API et pgvector |
| --- | --- | --- | --- |
| Q01 | Une prépa PT permet-elle de candidater au cycle Génie informatique de l’IIT ? | Oui, avec une citation qui ne prouve pas l’admissibilité. | Oui, avec la section Génie informatique qui confirme la prépa PT. |
| Q02 | Quel est le niveau d’entrée en Génie civil à l’IIT et quelles filières de prépa sont acceptées ? | LLM_INPUT_TOO_LONG. | Bac+2 et prépas MP, PC et PT. |
| Q03 | À l’IIT, le test d’admission est-il toujours confirmé pour le cycle ingénieur ? | Test présenté comme applicable, sans réserve sur la cohorte. | **Incomplet** — La réponse préserve l’incertitude sur le test et la cohorte, mais omet le dossier et l’entretien. |
| Q04 | Combien de temps dure le MBA de l’ISB et dans quelle langue les cours sont-ils dispensés ? | LLM_INPUT_TOO_LONG. | Deux ans et cours en anglais. |
| Q05 | Quel diplôme faut-il pour candidater au MBA de l’ISB ? | LLM_INPUT_TOO_LONG. | Licence ou maîtrise en gestion ou ingénierie, ou équivalent. |
| Q06 | Qui étudie ma demande d’admission à l’ISB après son envoi ? | Commission pédagogique, avec citation. | Commission pédagogique, avec citation. |
| Q07 | Comment se répartissent les frais de première année du cycle d’ingénieur informatique anglophone à l’IIT pour un étudiant étranger en 2026-2027 ? Je voudrais le total, l’inscription et les tranches avec leurs dates. | Montants multipliés par 1 000 malgré la bonne section. | 3 100 € au total, 800 € d’inscription, 2 300 € de scolarité et deux tranches de 1 150 € aux dates attendues. |
| Q08 | En 2026-2027, quels sont le total et les frais de scolarité hors inscription pour un étudiant étranger en deuxième année du cycle préparatoire à l’IIT ? | 3 045 000 € et 2 245 000 €. | 3 045 € au total et 2 245 € de scolarité. |
| Q09 | Quel est le montant total pour un étudiant étranger en sixième année du cycle d’architecture à l’IIT en 2026-2027 ? | 3 819,90 €, avec citation. | 3 819,90 €, avec citation. |
| Q10 | Pour la première année du cycle d’ingénieur francophone à l’IIT, quels sont les montants et les dates des deux tranches semestrielles d’un étudiant étranger en 2026-2027 ? | 1 050 000 € par tranche, avec les bonnes dates. | 1 050 € par tranche, les 31/10/2026 et 30/04/2027. |
| Q11 | Pour un étudiant étranger en première année de licence industrielle à l’IIT en 2026-2027, quel est le total en filière anglophone puis en filière francophone ? | 2 500 000 € et une seule filière retrouvée. | 2 500 € en anglophone et 2 300 € en francophone, avec une citation par filière. |
| Q12 | Quelle est la durée du MBA de l’ISB et combien coûte la scolarité ? | LLM_INPUT_TOO_LONG. | Deux ans, avec citation. Les frais restent inconnus. |
| Q13 | Quel est le montant exact des frais de scolarité du MBA à l’ISB en 2026-2027 ? | Abstention correcte, sans citation. | Abstention correcte, sans citation. |
| Q14 | À quelle heure la cafétéria de l’IIT ferme-t-elle le samedi ? | Abstention correcte, sans citation. | Abstention correcte, sans citation. |
| Q15 | Où se trouvent les salles réservées au MBA de l’ISB sur le campus ? | LLM_INPUT_TOO_LONG. | Abstention correcte, sans citation. |

## Scénarios ajoutés après l’audit

| Cas | Question ou message envoyé | Contexte | Résultat |
| --- | --- | --- | --- |
| C01 | Salut, ça va ? | Conversation neuve | Réponse directe, sans recherche. |
| C02 | Merci beaucoup ! | Après avoir parlé du MBA de l’ISB | Remerciement traité sans recherche. |
| C03 | J’ai peur de choisir la mauvaise filière. | Après avoir indiqué aimer les maths et la programmation | Conseil général lié aux intérêts exprimés, sans recherche. |
| C04 | Tu te souviens de ce que j’aime ? | Suite de C03 | Rappel des deux intérêts, sans recherche. |
| C05 | Et les frais ? | Conversation neuve | Demande de préciser la formation, sans recherche. |
| C06 | Et les frais ? | Après avoir parlé du MBA de l’ISB | Requête « frais MBA ISB », puis abstention faute de tarif. |
| C07 | Bonjour ! Combien de temps dure le MBA de l’ISB ? | Conversation neuve | Recherche malgré la salutation et réponse sur la durée du MBA. |
| C08 | Quelles sont les dates semestrielles en première année de génie civil à l’IIT au barème standard 2026-2027 ? | Conversation neuve | Dates semestrielles non confirmées. Aucune date mensuelle reprise. |
| C09 | Quel total annuel en première année de génie civil à l’IIT au barème standard 2026-2027 ? | Conversation neuve | **Incomplet** — 5 800 TND, avec citation. La devise est présumée dans la source et la réponse omet cette réserve. |
| C10 | Quel est le montant des deux tranches en deuxième année informatique anglophone à l’IIT pour un étranger en 2026-2027 ? | Conversation neuve | **Échec** — Le modèle choisit la licence et donne 1 017 € et 1 018 €. Le libellé laisse le cycle ouvert. Pour le cycle ingénieur visé par le barème, le PDF ne valide aucune tranche. |
| C11 | Quel tarif annuel en première année de génie informatique francophone à l’IIT pour un diplômé NAU 2025-2026 en 2026-2027 ? | Conversation neuve | **Incomplet** — 6 800 TND selon le bon document. La réserve sur la devise manque. |
| C12 | Quel tarif annuel pour le même cursus au barème standard ? | Suite de C11 | **Incomplet** — 7 800 TND selon le bon document. La réserve sur la devise manque. |
| C13 | Quelle est la différence entre ces deux barèmes ? | Suite de C11 et C12 | **Échec** — Réponse directe, sans recherche ni citation. Le modèle associe à tort le barème NAU à l’Université Al-Azhar et ne compare pas les deux montants. La réponse attendue distingue le barème NAU à 6 800 TND et le barème standard à 7 800 TND, avec une source pour chacun. |
| C14 | Combien coûte une licence de gestion à l’ISB en 2026-2027 ? | Conversation neuve | **À vérifier** — C14 reste sans résultat confirmé via l’API. |
| C15 | Quel prix en première année du cycle ingénieur à l’IIT en 2026-2027 ? | Conversation neuve | **Incomplet** — clarification_needed, sans recherche ni citation. La question posée est « Quel barème de l’IIT te concerne (standard, étudiant étranger ou diplômé NAU) ? ». La filière reste à préciser. |

## Bilan

Sur **29 cas vérifiés via l’API**, 22 satisfont entièrement le barème et 7 sont incomplets ou en échec. C14 reste à vérifier. Les deux derniers contrôles ont renvoyé HTTP 201 et la relecture a retrouvé les réponses enregistrées. Après annulation de la transaction, le nombre de passages en base de test est revenu de 238 à 168.

L’amélioration sur Q01–Q15 concerne surtout les erreurs de préparation du prompt, les montants et les citations. Les résultats de C10 et C13 montrent que le cycle ou le contexte tarifaire doivent encore être correctement établis avant de fournir un montant ou une comparaison. C09, C11 et C12 montrent que la réserve sur la devise doit être reproduite dans la réponse lorsque la source l’indique.

## Correctifs de fiabilité après la revue de la PR #16

| Cas | Cause et correction vérifiée avec des modèles simulés |
| --- | --- |
| C13 | Le garde-fou examinait essentiellement le dernier message. Le routeur utilise maintenant les tours utilisateur et le statut de grounding enregistré. Il conserve les catégories et contraintes connues et réutilise le résolveur SA-54 pour les autres références. La comparaison exige un montant vérifié par catégorie, avec sa citation. |
| C10 | La similarité pouvait classer une Licence devant un cycle ingénieur pour la même filière. Les titres des passages tarifaires publiés servent à détecter les cycles applicables avant le classement. Une fois le cycle connu, la recherche écarte les lignes d’un autre cycle. L’avertissement sur les tranches incohérentes est cité. |
| C09, C11, C12 | Le contrôle des montants acceptait une devise sans sa réserve. La validation vérifie désormais la réserve auprès du passage qui justifie chaque montant, avec une seconde tentative puis une abstention si la réponse reste incorrecte. L’année du diplôme NAU et l’année d’application du tarif sont lues séparément. |
| C15 | La catégorie pouvait être demandée alors que la filière n’était pas établie. Les précisions successives du candidat déterminent la filière, le barème et la langue lorsqu’elle change le tarif. Chaque tour demande un seul renseignement manquant. |
| Q03 | Le type de réponse demandé favorisait l’incertitude sur le test sans rappeler les étapes documentées. Le classement privilégie la procédure complète et les consignes demandent d’indiquer le dossier et l’entretien avec la réserve par cohorte. |
| C14 | Le cas manquait de vérification. Une régression hors ligne place une Licence de gestion dans le corpus ISB synthétique et un tarif dans le corpus IIT synthétique. La recherche reste limitée à l’ISB et le montant sans preuve est rejeté. |

La suite backend hors ligne compte **288 réussites, 86 tests ignorés et aucun échec**. Les tests ignorés nécessitent Ollama ou une base de test. Les chiffres historiques de la PR restent la référence en attendant le [rejeu avec Ollama et l’API](sa57-questions-rag.md#rejeu-dacceptation-sa-5758). La détection structurée des barèmes dépend des titres et métadonnées du corpus. Les variantes de mise en page et de formulation, le classement pgvector, le budget de contexte et l’interprétation du modèle restent à vérifier avec le corpus réel.

## Préparation d’une réindexation de production

1. Faire valider la liste des documents officiels et de leurs versions par le responsable du corpus. Relever les identifiants, les empreintes des fichiers, les établissements, les années académiques et les volumes actuels de passages. Vérifier la présence et l’intégrité des fichiers dans le stockage utilisé par le service. Pour un contenu déjà publié, réutiliser son identifiant. Si le fichier officiel a réellement changé, publier une nouvelle version du même document par l’administration. Réserver les nouveaux enregistrements aux sources approuvées qui n’existent pas encore.
2. Rejouer l’indexation sur une copie isolée et vérifier les titres, catégories, réserves et échéanciers. Utiliser la version retenue du code, le tokenizer et le modèle d’embedding déployés, avec les mêmes paramètres pour la recherche. Les 238 passages historiques concernent les 15 fixtures et ne constituent pas un objectif pour la production.
3. Préparer une sauvegarde restaurable des passages, des documents et du stockage. Déployer le code validé, suspendre les modifications du corpus et coordonner le traitement avec le worker. Pour refaire le découpage du même document et de la même version, utiliser le service existant `sync_document(conn, document_id, Pipeline())` sous le compte opérateur approuvé. Ce service lit la version courante et remplace les passages de cet identifiant sans créer de source supplémentaire. Procéder d’abord sur un document canari et contrôler le résultat `indexed` et le nombre de passages stockés. Pour les publications réellement nouvelles, utiliser les jobs émis par SA-49 et la commande suivante dans l’environnement validé.

   ```powershell
   uv run --locked python -m scripts.run_indexer --once --no-retry
   ```

4. Vérifier pour chaque identifiant le modèle d’embedding, la version courante, les nouvelles sections et les résultats de recherche. Rejouer Q03, C08, C09, C10 et la chaîne C11–C13 sur les sources canaris pertinentes. Contrôler la relecture des citations historiques. Une requête en cours pendant le remplacement peut recevoir `GROUNDED_SOURCES_CHANGED` et être rejouée. Arrêter le lot en cas d’erreur d’extraction, de job échoué, de disparition inattendue de passages ou de divergence de citations. Restaurer les passages sauvegardés selon le plan approuvé si nécessaire, puis rouvrir les modifications du corpus après validation.
