# SA-76 — Démarches guidées par l'agent

SA-76 connecte le chat candidat aux services existants de préinscription SA-74 et de rendez-vous SA-75. Le modèle interprète l'intention, sélectionne des consultations prédéfinies et demande une précision si la formation ou la candidature est ambiguë. Le backend vérifie les choix, prépare un récapitulatif déterministe et exécute uniquement après la décision explicite SA-63. `GUIDED_ACTIONS_ENABLED` est désactivé par défaut.

## Parcours et responsabilités

Le routage SA-61 conserve les réponses directes, le RAG et ses citations SA-55, le catalogue SA-65/66 et les limites SA-62 (deux tours de sélection, trois appels). La route métier est réservée au candidat authentifié. Lorsqu'un candidat ne connaît pas le code formation, l'agent peut consulter le catalogue et proposer une formation effectivement trouvée. S'il existe plusieurs candidatures éligibles, il demande laquelle utiliser. La réponse `guided_step`, typée et vérifiée côté serveur, ouvre le formulaire ou le sélecteur adapté. Elle n'est pas un reçu et n'est pas persistée ; après rechargement le candidat retrouve le panneau de choix et tout état de confirmation SA-63 conservé.

Le formulaire sécurisé recueille les valeurs du profil sans les transmettre à Ollama. Chaque création/reprise de brouillon, modification, soumission et réservation produit une proposition distincte. La soumission exige une case de consentement cochée par le candidat avant la proposition, puis une confirmation SA-63. Un message texte « oui » ne confirme aucune opération. Le visiteur reçoit une invitation à se connecter ; le transfert SA-29 reste soumis à son consentement propre.

Le panneau n'affiche que les programmes réellement renvoyés par le catalogue. Les campagnes sont filtrées par statut et date réelle en Tunisie ; les campagnes de démonstration expirées ne sont jamais présentées comme ouvertes. Un brouillon sans campagne demeure possible selon SA-74. Pour réserver, le candidat choisit un identifiant de créneau exact parmi les disponibilités SA-75 et voit l'établissement et l'heure `Africa/Tunis` dans le récapitulatif. Une disponibilité périmée exige une nouvelle proposition.

## Registre stable pour SA-67

`agent_security.SCOPED_TOOLS` porte neuf identifiants immuables de version 1. Tous exigent le rôle `candidate` et des ressources propres au compte.

| Identifiant | Nature | Données autorisées pour le modèle / opération après confirmation |
| --- | --- | --- |
| `list_my_applications` | Lecture | Identifiant, formation, établissement, statut et année de campagne ; pas de valeurs de profil |
| `get_pre_registration_options` | Lecture | Formation vérifiée, années de campagnes réellement ouvertes, noms des champs requis |
| `get_my_application` | Lecture | Statut et noms des champs manquants d'un dossier propre |
| `list_available_appointment_slots` | Lecture | Créneaux SA-75 d'une candidature éligible propre |
| `list_my_appointments` | Lecture | Identifiants et horaires des réservations propres |
| `create_or_resume_draft` | Protégé | SA-74 `create_or_resume`, source `chatbot` |
| `update_application_draft` | Protégé | SA-74 `update_draft` |
| `submit_application` | Protégé | SA-74 `submit`, consentement authentifié du formulaire |
| `reserve_appointment` | Protégé | SA-75 `confirm_appointment`, créneau choisi dans l'interface |

Les cinq lectures privées et les lectures publiques pertinentes peuvent être sélectionnées par le modèle. Les quatre outils protégés sont appelés par le formulaire via le même dispatcher SA-63 ; le modèle ne reçoit ni leurs arguments privés, ni un pouvoir de consentement. `enabled_tool_names()` est l'unique point d'intersection entre registre, drapeau de déploiement et future restriction administrative SA-67. Le drapeau retire seulement ces neuf identifiants ; les six outils publics SA-65/66 restent indépendants. SA-67 pourra restreindre l'ensemble, jamais ajouter des droits. Le dispatcher et `protected_spec()` relisent la disponibilité, y compris juste avant l'exécution d'une confirmation en attente. Khaled peut ajouter sa configuration à ce point sans créer un autre registre ni contourner les rôles.

Les fichiers susceptibles de se chevaucher avec SA-67 sont `agent_security.py`, `agent.py`, `catalogue_agent.py` et la documentation des outils. Conserver la liste d'identifiants et l'intersection de politiques ; intégrer la lecture administrative cohérente avec la transaction d'exécution conformément au contrat SA-63.

## API et transactions

`POST /api/v1/candidates/me/conversations/{conversation_id}/actions/proposals` accepte un `tool_name` parmi les quatre outils protégés, ses `arguments` typés et `expected_latest_message_id`. La réponse `201 CandidateMessageExchange` contient `assistant_message.protected_action` au statut `pending`. Aucune écriture métier n'a eu lieu. La connexion quitte chaque transaction de lecture avant l'inférence Ollama ; préparation et revalidation utilisent des transactions courtes. La création du message de proposition et de la confirmation est atomique avec l'annulation de la proposition précédente.

Le candidat confirme ou annule via l'endpoint SA-63 existant, avec seulement `decision`. La préparation et la décision suivent l'ordre compte → session → conversation → confirmation → candidature → créneau. La revalidation compare les identifiants, le statut, la formation, la campagne, les horodatages pertinents et l'empreinte de **toutes** les valeurs du profil soumises, même si le profil reste complet. La réservation revérifie le créneau et les conflits après les verrous. L'exécuteur appelle SA-74/75 dans le savepoint SA-63. Une erreur métier attendue inscrit un état terminal avant la réponse d'erreur ; une erreur inattendue annule l'opération. Les confirmations expirent après dix minutes selon l'heure PostgreSQL et ne sont utilisables qu'une fois.

Pour `update_application_draft`, le récapitulatif présente la formation, l'établissement et la campagne **après** modification. Si la formation passe à un autre établissement sans nouvelle campagne explicite, la campagne devient « aucune campagne sélectionnée », conformément à SA-74. La confirmation conserve et revérifie cette sélection résultante, y compris les libellés et l'état de la campagne, avant d'exécuter la modification.

Le reçu `executed` contient une référence issue du service métier et, pour SA-76, des champs facultatifs : `effect` (`created`, `updated`, `existing`), `application_status` provenant de l'enum `application_status` et `appointment_confirmed_at` provenant de la ligne réservée. Les anciens reçus SA-63 sans ces champs restent valides. Le frontend n'affiche un succès que depuis ce reçu typé, jamais depuis la prose de l'assistant. `GET` de conversation et décisions utilisent `Cache-Control: private, no-store`. Les arguments et instantanés internes ne sont pas envoyés au modèle, aux journaux ni aux réponses. Les échanges de proposition et de décision restent exclus de l'historique modèle.

SA-76 ne demande aucune migration : la révision `0019_agent_action_confirmation` porte déjà la liaison compte/session/conversation/messages, les arguments, l'état attendu et le résultat. Il n'existe aucun changement aux schémas métier SA-74/75. Aucun outil d'équivalence ou de décision académique n'est enregistré.

## Vérification

Les tests unitaires couvrent les schémas stricts, la disponibilité des outils et les changements de valeurs de profil. Les tests Ollama simulés vérifient la sélection des lectures et l'ouverture du formulaire vérifié. Les tests PostgreSQL locaux utilisent candidats, formations, campagnes et créneaux synthétiques ; ils vérifient les deux parcours, refus inter-comptes, consentement, concurrence, rejeu, politique désactivée, campagne modifiée et créneau périmé. Les suites SA-55/62/63/65/66, les vérifications frontend et le contrat OpenAPI restent des régressions obligatoires.
