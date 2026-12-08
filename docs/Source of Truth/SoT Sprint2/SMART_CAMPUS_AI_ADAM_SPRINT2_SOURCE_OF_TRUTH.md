# SmartCampus AI — Adam’s Sprint 2 Source of Truth

**Sprint:** SERVICES ET IA · **Team:** Team 04, Groupe 5 (Mharza) · **Owner:** Ahmed Adam Boussarsar, Member B and team leader · **Evidence snapshot:** 8 December 2026.

**Purpose.** Use this reference to plan and verify Adam’s Sprint 2 work on the SmartCampus AI application. VisioraAI is the university’s supervision platform. The investigation used its authenticated browser interface and opened the Sprint 2 records individually.

**Evidence methodology.** **[Live]** records what was visible in VisioraAI, including verbatim French descriptions and original spellings. **[Brief]** cites the original university PDF. **[Distribution]** cites the Sprint 2 allocation DOCX. **[Approved]** cites the professor-requested decision recorded in the Sprint 1 reference and confirmed in the investigation brief. **[Baseline]** cites the supplied Sprint 1 reference and continuity notes, with historical verification dates where applicable. **[Recommendation]** identifies engineering proposals and suggested checks. **Not available** means the specified source/view did not expose the information. Track leads, estimates and documented dependencies come from the allocation, and actual assignees come from the live individual records.

## 1. Project overview and approved scope

SmartCampus AI supports academic orientation and admissions for IIT and ISB through a conversational agent. It gathers a candidate’s academic background, interests, preferences, goals and constraints, retrieves official information, compares suitable pathways, explains recommendations with sources and guides the candidate through the relevant next action. Official decisions remain with authorized humans. [Brief, pp. 1–4]

The professor-requested decision dated 27 November 2026 supersedes the original PDF’s actor taxonomy. [Approved]

| Actor | Application identity | Sprint 2 boundary |
|---|---|---|
| Visiteur | Anonymous guest | Public chat and permitted information queries. Preserve the existing guest session and explicit consent/ownership rules for conversation transfer. |
| Candidat | `candidate` | Grounded answers, personalized guidance and ownership-scoped equivalence, pre-registration, appointment and interview workflows. |
| Responsable entretiens et rendez-vous | `interviewer` | Interview and appointment duties within the professional role’s scope and applicable resource rules. |
| Administrateur | `admin` | Configuration, account/access management, official RAG sources, orientation/QCM settings and oversight. Former academic supervision and Direction responsibilities are consolidated here. |

The two professional roles are independent. The phrase *« En tant que responsable »* in SA-40 is historical/general backlog wording. The approved scope assigns official-source administration to **Administrateur**. Prioritize trustworthy retrieval, agent routing, academic orientation and human review. Implement conventional endpoints and interface elements where the sprint’s AI workflows require them. [Approved; Recommendation]

## 2. Relevant requirements and technical boundaries

| Area | Requirement and evidence |
|---|---|
| Official knowledge | [Brief, pp. 1–3; Live SA-39, SA-51] Use published official IIT/ISB sources. Ingest material, maintain index freshness, retrieve relevant passages, cite sources and handle insufficient evidence explicitly. |
| Multilingual conversation | [Brief, pp. 1–4] French, Tunisian dialect and Arabizi, with text/audio and model adaptation/evaluation at project level. [Live SA-56] This sprint explicitly calls for checking relevant French RAG answers and cases where sources are insufficient. |
| Academic orientation | [Brief, pp. 1–2; Live SA-59, SA-64] Use the candidate’s profile and goals, explain compatible paths, and obtain admission requirements and tariffs from institutional data. |
| Agentic workflows | [Live SA-59, SA-60, SA-62 and SA-63] Compare Single Agent, Multi-Agent and hybrid options. Let the LLM select tools and use their results. Keep sensitive actions behind backend controls, role and ownership checks, confirmation and logging. |
| Candidate services | [Live SA-68] Implement the service-side flows for equivalence pre-analysis, pre-registration, appointments and a tailored interview with a competency report. Equivalence is explicit in the backlog. |
| Human oversight | [Brief, pp. 1–4; Live SA-69, SA-72] Explain preliminary findings and prepare human review. Keep official academic decisions under human authority. |
| Stack scope | [Brief, pp. 3–4] Technology examples include Next.js/React, NestJS/FastAPI, PostgreSQL, LangGraph, Whisper, open LLMs and pgvector/FAISS/Chroma. [Baseline; Distribution] FastAPI and PostgreSQL underpin the project work. The DOCX names pgvector for the Sprint 2 vector-store work. Concrete model, tool schema and transport contracts require team alignment. |

## 3. Sprint 1 technical baseline

| Foundation | Evidence carried into Sprint 2 |
|---|---|
| Application skeleton and contracts | [Baseline] Member B’s SA-3/4/5/7/8 covered actors/workflows, architecture, API contracts, FastAPI and frontend skeletons. Reuse existing API and error conventions and the approved Stitch visual direction where a UI seam is needed. |
| Sessions and auth | [Baseline; Approved] SA-25/26/28/29 cover anonymous sessions, memory, candidate/staff auth and consent-based guest transfer. The dated decision records applied migration `0008_simplify_roles`, the three authenticated roles, candidate ownership, admin provisioning and activation invitations, and resource-scoped interviewer profile access at `interview_scheduled`. `institution_id` alone grants zero staff permissions. Staff access excludes private chat history and auth secrets. Appointment invitation handling is distinct from account activation invitations. |
| Relational and catalog data | [Distribution §§1, 3] Member A’s 18-table relational design, migrations and seeds include `source_document`, `document_chunk` with pgvector and `sync_job`. Orientation and matching draw on `candidate_profile`, `recommendation`, `accepted_background` and catalog/admission/tariff data. |
| AI foundations | [Distribution §§1, 5; Baseline] Member C’s LLM/embedding selection, crawler work, evaluation and conversation memory support extraction, retrieval and agent execution. Confirm the actual integration interfaces and deployed configuration with C before building against them. |
| Historical verification boundary | [Baseline] The 27 November note records migration and catalog verification at that time. This Sprint 2 investigation used the backlog and supplied documents for evidence about implementation. |

## 4. Team organization

| Track | Person | Documented scope | Allocation |
|---|---|---|---|
| A | Afra Kout | Documents, knowledge base, catalog tools, orientation and equivalence matching | 9 tasks · approx. 56 h |
| B | Ahmed Adam Boussarsar | Candidate services, answer API, secure agent execution, interactive interview and reports | 9 tasks · approx. 56 h |
| C | Khaled Cherif | Extraction, embeddings, retrieval/evaluation, agent orchestration and interview question bank | 10 tasks · approx. 57 h |

Names and track letters follow the current user-confirmed mapping. The DOCX labels Member A “Gh,” assigns planning leads A → SA-39 and B → SA-68, and estimates approximately 169 h total (§§2, 6). Compare these planning roles with the individual assignees and Epic/Story `Responsible` fields below.

## 5. Sprint 2 overview

| Field | Verified finding |
|---|---|
| Official label | **SERVICES ET IA** |
| Dates | **23 November → 6 December 2026**. The UI displays 13 days. |
| Status | **Ended**. The sprint view says the deadline has been reached and unfinished tasks stay in this sprint until done. |
| Progress | **0/28 done (0%)**, 28 unfinished. All 28 individual records displayed **To do** at inspection. |
| Scope | 4 Epics, 10 User Stories, 28 tasks. Epic counters are SA-39 (0/8), SA-51 (0/5), SA-59 (0/6) and SA-68 (0/9). |
| Team | Team 04, Groupe 5 (Mharza). The Members view shows 3 of 5 seats used and 0 invitations. Ahmed Adam Boussarsar is the leader. Live display names are Ahmed Adam Boussarsar, Afraa Kout and khaled cherif. |

**[Live] Exact French sprint goal**

> Développer et intégrer les principaux services de l’application, mettre en place les fonctionnalités liées à l’IA et valider leur bon fonctionnement à travers des tests.

The Sprints view supplied the authoritative sprint totals. The Backlog header also shows project-wide counts, including when the [Sprint 2 filter](https://www.visioraai.com.tn/teams/01a110c5-1e1a-7662-a910-a570e7158298/backlog?sprint=01a207ab-79c5-7180-b32f-80a8cfc6122a) is applied. The filtered Epic rows and the Sprints view agree on the four Epic records. **[Distribution §§1–2]** The allocation is dated 24 November 2026 and gives workload estimates by track.

## 6. Complete live Epic and User Story hierarchy

[Live] Every Epic, Story and child task below was opened. The descriptions are transcribed from the visible records. The counters are **done / total tasks** and **Responsible** is the Epic/Story field. Task assignees are from the individual task records. Backlog spelling is preserved.

### Hierarchy at a glance

| Epic | Story | Child tasks (live IDs) |
| --- | --- | --- |
| SA-39 | SA-40 · Gérer et publier les documents officiels | SA-41, SA-42 |
| SA-39 | SA-43 · Préparer les documents pour la recherche intelligente (RAG) | SA-44, SA-45, SA-46 |
| SA-39 | SA-47 · Synchroniser automatiquement PostgreSQL et la base de données verctorielle | SA-48, SA-49, SA-50 |
| SA-51 | SA-52 · Répondre aux candidats à partir des documents officiels | SA-53, SA-54, SA-55 |
| SA-51 | SA-56 · Évaluer la qualité du système RAG | SA-57, SA-58 |
| SA-59 | SA-60 · Concevoir et développer l'orchestration de l'agent IA | SA-61, SA-62, SA-63 |
| SA-59 | SA-64 · Proposer une orientation adaptée au profil du candidat | SA-65, SA-66, SA-67 |
| SA-68 | SA-69 · Obtenir une pré-analyse des équivalences académiques | SA-70, SA-71, SA-72 |
| SA-68 | SA-73 · Effectuer une préinscription et réserver un rendez-vous | SA-74, SA-75, SA-76 |
| SA-68 | SA-77 · Passer un entretien intelligent et recevoir un rapport de compétences | SA-78, SA-79, SA-80 |

### SA-39 — Gestion documentaire et alimentation de la base de connaissances

**[Live]** High · 0/8 done · Responsible: Unassigned · Sprint: SERVICES ET IA

> Mettre en place la gestion des documents officiels de l'établissement et leur transformation en connaissances utilisables par l'agent IA. Chaque ajout, modification ou retrait doit être répercuté automatiquement dans la base vectorielle.

#### SA-40 — Gérer et publier les documents officiels

**[Live]** Medium · 0/2 done · Responsible: Unassigned · Sprint: SERVICES ET IA · Epic: SA-39

> En tant que responsable, je veux importer, organiser, modifier et publier les documents de l'établissement afin que l'agent IA utilise uniquement des sources officielles et à jour.

| Task | Title | Assignee | Status | Priority |
| --- | --- | --- | --- | --- |
| SA-41 | Développer les API de gestion des documents | Afraa Kout | To do | High |
| SA-42 | Enregistrer les fichiers et leurs informations | Afraa Kout | To do | Medium |

#### SA-43 — Préparer les documents pour la recherche intelligente (RAG)

**[Live]** High · 0/3 done · Responsible: Unassigned · Sprint: SERVICES ET IA · Epic: SA-39

> Développer un traitement automatique permettant d’extraire le texte des documents officiels, de le découper en passages pertinents, de générer leurs représentations vectorielles (embeddings) et de les enregistrer dans la base de données vectorielle afin que l’agent IA puisse retrouver les informations nécessaires pour répondre aux questions des candidats.

| Task | Title | Assignee | Status | Priority |
| --- | --- | --- | --- | --- |
| SA-44 | Extraire le texte des documents | khaled cherif | To do | Medium |
| SA-45 | Découper les textes et générer les embeddings | khaled cherif | To do | High |
| SA-46 | Créer et alimenter la base de données vectorielle | Afraa Kout | To do | High |

#### SA-47 — Synchroniser automatiquement PostgreSQL et la base de données verctorielle

**[Live]** Medium · 0/3 done · Responsible: Unassigned · Sprint: SERVICES ET IA · Epic: SA-39

> Mettre en place un processus automatique qui détecte la publication, la modification ou la suppression d'un document dans PostgreSQL et met à jour les passages correspondants dans la base de données vectorielle, sans intervention manuelle.

| Task | Title | Assignee | Status | Priority |
| --- | --- | --- | --- | --- |
| SA-48 | Détecter les changements des documents | Afraa Kout | To do | Medium |
| SA-49 | Automatiser le traitement et l'indexation | Afraa Kout | To do | Medium |
| SA-50 | Gérer les modifications, suppressions et erreurs | Afraa Kout | To do | Medium |

### SA-51 — Recherche documentaire RAG et fiabilité des réponses

**[Live]** Medium · 0/5 done · Responsible: Unassigned · Sprint: SERVICES ET IA

> Connecter la recherche dans les documents officiels au LLM pour produire des réponses accompagnées de leurs sources. Vérifier la qualité des passages retrouvés et limiter les réponses non justifiées.

#### SA-52 — Répondre aux candidats à partir des documents officiels

**[Live]** Medium · 0/3 done · Responsible: Unassigned · Sprint: SERVICES ET IA · Epic: SA-51

> En tant que candidat, je veux recevoir des réponses fondées sur les documents publiés par l'établissement afin d'obtenir des informations fiables sur les formations et les conditions d'admission.

| Task | Title | Assignee | Status | Priority |
| --- | --- | --- | --- | --- |
| SA-53 | Développer la recherche dans la base vectorielle | khaled cherif | To do | Medium |
| SA-54 | Transmettre les passages retrouvés au LLM | khaled cherif | To do | Medium |
| SA-55 | Créer une API de réponse avec sources | Ahmed Adam Boussarsar | To do | Medium |

#### SA-56 — Évaluer la qualité du système RAG

**[Live]** Medium · 0/2 done · Responsible: Unassigned · Sprint: SERVICES ET IA · Epic: SA-51

> Préparer et exécuter des tests pour vérifier que le RAG retrouve les bons documents, génère des réponses pertinentes en français et indique correctement les cas où les sources ne permettent pas de répondre.

| Task | Title | Assignee | Status | Priority |
| --- | --- | --- | --- | --- |
| SA-57 | Préparer les questions de test du RAG | khaled cherif | To do | Medium |
| SA-58 | Tester et améliorer la recherche RAG | khaled cherif | To do | Medium |

### SA-59 — Orchestration de l'agent et orientation académique

**[Live]** Medium · 0/6 done · Responsible: Unassigned · Sprint: SERVICES ET IA

> Permettre à l'agent de comprendre la demande du candidat, de choisir un outil adapté et d'utiliser les données de l'établissement pour proposer une orientation. Les opérations sensibles restent contrôlées par le Backend.

#### SA-60 — Concevoir et développer l'orchestration de l'agent IA

**[Live]** Medium · 0/3 done · Responsible: Unassigned · Sprint: SERVICES ET IA · Epic: SA-59

> Comparer les architectures Single Agent, Multi-Agent et hybride, puis développer une solution simple permettant au LLM de sélectionner les outils métier, d'utiliser leurs résultats et de poursuivre la conversation selon des règles contrôlées.

| Task | Title | Assignee | Status | Priority |
| --- | --- | --- | --- | --- |
| SA-61 | Choisir l'architecture agentique | khaled cherif | To do | Medium |
| SA-62 | Développer la sélection et l'appel des outils | khaled cherif | To do | Medium |
| SA-63 | Sécuriser l'exécution des actions de l'agent | Ahmed Adam Boussarsar | To do | Medium |

#### SA-64 — Proposer une orientation adaptée au profil du candidat

**[Live]** Medium · 0/3 done · Responsible: Unassigned · Sprint: SERVICES ET IA · Epic: SA-59

> En tant que candidat, je veux présenter mon parcours scolaire et mes objectifs afin que l'agent me recommande des formations adaptées et m'explique les conditions d'admission et les tarifs officiels.

| Task | Title | Assignee | Status | Priority |
| --- | --- | --- | --- | --- |
| SA-65 | Connecter les outils de consultation des formations | Afraa Kout | To do | Medium |
| SA-66 | Développer le parcours d'orientation personnalisée | Afraa Kout | To do | Medium |
| SA-67 | Préparer la configuration des outils disponibles | khaled cherif | To do | Medium |

### SA-68 — Services de préinscription, d'équivalence et d'entretien

**[Live]** High · 0/9 done · Responsible: Unassigned · Sprint: SERVICES ET IA

> Développer les services Backend et IA qui permettront aux candidats de faire étudier une équivalence, de déposer une préinscription, de réserver un rendez-vous et de passer un entretien personnalisé.

#### SA-69 — Obtenir une pré-analyse des équivalences académiques

**[Live]** Medium · 0/3 done · Responsible: Unassigned · Sprint: SERVICES ET IA · Epic: SA-68

> En tant que candidat, je veux transmettre mes relevés et programmes de mastère afin que Smart Campus compare les matières étudiées avec le cycle ingénieur et me présente une estimation des équivalences possibles.

| Task | Title | Assignee | Status | Priority |
| --- | --- | --- | --- | --- |
| SA-70 | Créer le dossier de demande d'équivalence | Ahmed Adam Boussarsar | To do | Medium |
| SA-71 | Comparer les matières et calculer les correspondances | Afraa Kout | To do | Medium |
| SA-72 | Générer le rapport et préparer la décision humaine | Ahmed Adam Boussarsar | To do | Medium |

#### SA-73 — Effectuer une préinscription et réserver un rendez-vous

**[Live]** Medium · 0/3 done · Responsible: Unassigned · Sprint: SERVICES ET IA · Epic: SA-68

> En tant que candidat, je veux transmettre ma demande de préinscription et choisir un rendez-vous disponible afin de poursuivre mes démarches auprès de l'établissement.

| Task | Title | Assignee | Status | Priority |
| --- | --- | --- | --- | --- |
| SA-74 | Développer le service de préinscription | Ahmed Adam Boussarsar | To do | Medium |
| SA-75 | Développer la gestion des rendez-vous | Ahmed Adam Boussarsar | To do | Medium |
| SA-76 | Permettre à l'agent d'accompagner ces démarches | Ahmed Adam Boussarsar | To do | Medium |

#### SA-77 — Passer un entretien intelligent et recevoir un rapport de compétences

**[Live]** Medium · 0/3 done · Responsible: Unassigned · Sprint: SERVICES ET IA · Epic: SA-68

> En tant que candidat, je veux passer un test adapté à la formation souhaitée afin de connaître mon niveau, mes compétences maîtrisées et les points à améliorer grâce à un rapport détaillé.

| Task | Title | Assignee | Status | Priority |
| --- | --- | --- | --- | --- |
| SA-78 | Créer la banque de questions et les critères d'évaluation | khaled cherif | To do | Medium |
| SA-79 | Développer l'entretien interactif | Ahmed Adam Boussarsar | To do | Medium |
| SA-80 | Évaluer les réponses et générer le rapport | Ahmed Adam Boussarsar | To do | Medium |

### Other members’ task records and integration context

All 19 peer tasks were opened. These verbatim descriptions cover the producer and consumer sides of the hand-offs in §8. Each record’s metadata and exact parent chain appear above.

#### SA-41 — Développer les API de gestion des documents

> Créer les API permettant au responsable d'ajouter un document, de consulter ses informations, de le modifier, de publier une nouvelle version ou de le retirer. Réserver ces opérations aux comptes autorisés.

#### SA-42 — Enregistrer les fichiers et leurs informations

> Stocker les fichiers importés et enregistrer dans PostgreSQL leur titre, leur catégorie, la formation associée, leur version et leur statut de publication. Conserver le lien entre chaque fichier et ses informations.

#### SA-44 — Extraire le texte des documents

> Développer un service qui lit les fichiers PDF et DOCX et récupère leur texte en conservant, si possible, les titres et les sections. Signaler les documents illisibles ou dont l'extraction est incomplète.

#### SA-45 — Découper les textes et générer les embeddings

> Définir comment découper un document en passages cohérents (chunks), puis générer un embedding pour chaque passage à l'aide d'un modèle adapté au français. Associer les informations de source à chaque passage.

#### SA-46 — Créer et alimenter la base de données vectorielle

> Configurer la base de données vectorielle pour enregistrer les embeddings et les informations associées aux passages des documents. Ajouter des documents de test et vérifier que la recherche retourne uniquement les informations provenant des documents publiés et autorisés.

#### SA-48 — Détecter les changements des documents

> Enregistrer automatiquement chaque ajout, modification ou suppression d’un document dans une table dédiée de PostgreSQL, afin de conserver l’historique des changements et de garantir leur prise en compte par le processus de synchronisation avec la base de données vectorielle.

#### SA-49 — Automatiser le traitement et l'indexation

> Mettre en place un traitement automatique en arrière-plan qui détecte les ajouts, modifications ou suppressions de documents, extrait leur contenu, le découpe en passages, génère les embeddings et met à jour la base de données vectorielle. Assurer également le suivi de l'état de chaque traitement (en attente, en cours, terminé ou échoué).

#### SA-50 — Gérer les modifications, suppressions et erreurs

> Mettre à jour les passages lorsqu'un document change, supprimer ceux d'un document retiré et permettre la relance des traitements échoués. Éviter qu'une relance crée des doublons.

#### SA-53 — Développer la recherche dans la base vectorielle

> Développer un service de recherche sémantique permettant de retrouver, dans la base de données vectorielle, les passages les plus pertinents par rapport à la question du candidat. Vérifier que les résultats proviennent uniquement de documents publiés et autorisés, tout en évitant les passages en double.

#### SA-54 — Transmettre les passages retrouvés au LLM

> Associer la question du candidat, le contexte utile de la conversation et les passages retrouvés, puis les transmettre au LLM. Lui demander de répondre uniquement à partir des informations vérifiées.

#### SA-57 — Préparer les questions de test du RAG

> Constituer des questions en français sur les formations, les prérequis, les admissions et les tarifs. Indiquer les documents ou passages qui devraient permettre de répondre et prévoir des questions sans réponse connue.

#### SA-58 — Tester et améliorer la recherche RAG

> Exécuter le jeu de test, mesurer la pertinence des passages et la qualité des réponses, puis ajuster le découpage des documents et le nombre de passages récupérés si nécessaire.

#### SA-61 — Choisir l'architecture agentique

> Comparer les solutions possibles selon la complexité, le coût, les performances et les besoins du projet. Définir les décisions confiées à l'agent, les traitements réalisés par le Backend et les validations humaines nécessaires.

#### SA-62 — Développer la sélection et l'appel des outils

> Créer un mécanisme qui permet à l'agent d'identifier le besoin du candidat, de sélectionner un outil métier disponible et de traiter son résultat pour formuler la suite de la réponse.

#### SA-65 — Connecter les outils de consultation des formations

> Permettre à l'agent de consulter les API existantes pour obtenir les formations, les conditions d'admission et les tarifs publiés, sans inventer ces informations.

#### SA-66 — Développer le parcours d'orientation personnalisée

> Définir les informations à demander au candidat (diplôme, niveau, domaine et objectifs), les comparer aux prérequis des formations et produire des recommandations expliquées. Poser une question si le profil est incomplet.

#### SA-67 — Préparer la configuration des outils disponibles

> Créer une API permettant d'indiquer quelles sources et quels outils métier prédéfinis sont autorisés pour l'agent. Cette configuration pourra ensuite être gérée depuis le Dashboard responsable.

#### SA-71 — Comparer les matières et calculer les correspondances

> Comparer les matières du candidat aux programmes officiels du cycle ingénieur selon les contenus, compétences, crédits et volumes horaires disponibles. Calculer un taux indicatif et identifier les matières manquantes.

#### SA-78 — Créer la banque de questions et les critères d'évaluation

> Définir les tables et API nécessaires pour enregistrer les questions, les réponses de référence, les niveaux de difficulté et les critères de notation propres à chaque formation.

## 7. Detailed analysis of Adam’s nine tasks

[Live] All nine individual records show **Ahmed Adam Boussarsar**. Their `Description de la tâche` textboxes were blank. The records display a primary Description, Proofs, Teacher feedback, History and Assignment history. A separate acceptance-criteria or dependency field was unavailable. The French descriptions remain the authoritative task requirements. Completion checks below are engineering recommendations. The common helper text “Independent of the sprint” appears under the Parent control. The separate Sprint definition and official-plan control both confirm membership in SERVICES ET IA.

### SA-55 — Créer une API de réponse avec sources

- **[Live] Owner, status and priority:** Ahmed Adam Boussarsar · To do · Medium.
- **[Live] Sprint and hierarchy:** SERVICES ET IA · SA-51 → SA-52 · Répondre aux candidats à partir des documents officiels.
- **[Distribution §4] Estimate:** 5 h.
- **[Live] Proof and teacher feedback:** No proof submitted yet. No review yet.
- **[Live] Recorded history:** Created as To do (15d ago). 1d ago Assigned to Ahmed Adam Boussarsar by Ahmed Adam Boussarsar.

**[Live] Exact French description**

> Développer une API renvoyant la réponse de l'agent et les références des documents utilisés. Prévoir une réponse explicite lorsqu'aucun passage fiable n'a été trouvé.

- **Official requirement in English:** Expose the agent’s grounded answer and references to the official documents actually used. Make the insufficient-evidence case explicit.
- **Official acceptance criteria:** Separate criteria unavailable in the task and parent Story detail. Explicit behaviors are captured in the French description above.
- **[Recommendation] Implementation:** Reuse the FastAPI contract and agree a typed answer/source envelope with C. Resolve source identifiers on the server from retrieved, eligible passages. Map C’s insufficient-evidence signal to a clear user-facing answer without fabricated citations. Keep retrieval and prompt construction with C.
- **[Recommendation] Completion check:** An answerable query returns a supported claim and usable official references. An unanswerable query returns an explicit fallback and zero invented sources. Provider failure has an explicit service error, distinct from an ordinary insufficiency result.
- **Dependencies:** [Distribution §7] C SA-54 → SA-55. [Recommendation] Carry SA-53 provenance through SA-54 and expose fixtures to C’s SA-57/58.
- **[Distribution §4] Deliverable mapping:** Answer API with sources and an explicit fallback.

### SA-63 — Sécuriser l'exécution des actions de l'agent

- **[Live] Owner, status and priority:** Ahmed Adam Boussarsar · To do · Medium.
- **[Live] Sprint and hierarchy:** SERVICES ET IA · SA-59 → SA-60 · Concevoir et développer l'orchestration de l'agent IA.
- **[Distribution §4] Estimate:** 6 h.
- **[Live] Proof and teacher feedback:** No proof submitted yet. No review yet.
- **[Live] Recorded history:** Created as To do (15d ago). 1d ago Assigned to Ahmed Adam Boussarsar by Ahmed Adam Boussarsar.

**[Live] Exact French description**

> Vérifier les permissions avant chaque action, limiter les appels répétitifs et demander une confirmation explicite avant toute opération qui modifie des données, comme une préinscription.

- **Official requirement in English:** Check permissions before every action, limit repeated calls and require explicit confirmation before agent operations that alter data.
- **Official acceptance criteria:** Separate criteria unavailable in the task and parent Story detail. Explicit behaviors are captured in the French description above.
- **[Recommendation] Implementation:** Put authorization, candidate-resource scoping and tool input validation in the backend dispatch path. Distinguish public/read-only tools from writes. Bind confirmation to the authenticated actor and exact parameters and expire it. Add call limits and redacted execution logs. Keep policy and durable side effects in the service layer.
- **[Recommendation] Completion check:** Guest/private and cross-account requests are denied. A role-valid request with absent, expired, altered or reused confirmation is rejected. A valid confirmation executes the intended action once. Excessive repeats are limited and traces omit secrets.
- **Dependencies:** [Distribution §§4, 7] C SA-62/67 supplies tool calling and format. [Approved] Reuse the Sprint 1 role/ownership rules. [Recommendation] SA-63 gates SA-76.
- **[Distribution §4] Deliverable mapping:** Secured tool execution with roles, confirmation and logs.

### SA-70 — Créer le dossier de demande d'équivalence

- **[Live] Owner, status and priority:** Ahmed Adam Boussarsar · To do · Medium.
- **[Live] Sprint and hierarchy:** SERVICES ET IA · SA-68 → SA-69 · Obtenir une pré-analyse des équivalences académiques.
- **[Distribution §4] Estimate:** 5 h.
- **[Live] Proof and teacher feedback:** No proof submitted yet. No review yet.
- **[Live] Recorded history:** Created as To do (15d ago). 1d ago Assigned to Ahmed Adam Boussarsar by Ahmed Adam Boussarsar.

**[Live] Exact French description**

> Développer les API permettant au candidat identifié de déposer ses relevés et descriptifs de matières. Extraire les informations utiles et lui permettre de corriger les données récupérées.

- **Official requirement in English:** Accept transcripts and subject descriptions from an identified candidate. Extract useful information and let the candidate correct extracted values.
- **Official acceptance criteria:** Separate criteria unavailable in the task and parent Story detail. Explicit behaviors are captured in the French description above.
- **[Recommendation] Implementation:** Keep intake documents private and bind them to the candidate’s request. Store extracted and user-corrected fields with provenance and hand a normalized, reviewed record to A’s matching task. Reuse an existing extraction interface where it fits applicant data.
- **[Recommendation] Completion check:** An authenticated candidate can upload supported inputs, review the extraction and persist corrections. Poor extraction stays visibly incomplete and editable. Another candidate cannot access the record or files.
- **Dependencies:** [Distribution §4] Uses candidate identity and existing roles. [Recommendation] Agree the normalized subject payload with A (SA-71) and make the owned dossier available to SA-72.
- **[Distribution §4] Deliverable mapping:** Equivalence request intake and correctable structured data.

### SA-72 — Générer le rapport et préparer la décision humaine

- **[Live] Owner, status and priority:** Ahmed Adam Boussarsar · To do · Medium.
- **[Live] Sprint and hierarchy:** SERVICES ET IA · SA-68 → SA-69 · Obtenir une pré-analyse des équivalences académiques.
- **[Distribution §4] Estimate:** 6 h.
- **[Live] Proof and teacher feedback:** No proof submitted yet. No review yet.
- **[Live] Recorded history:** Created as To do (15d ago). 1d ago Assigned to Ahmed Adam Boussarsar by Ahmed Adam Boussarsar.

**[Live] Exact French description**

> Enregistrer les résultats de la comparaison dans un rapport associé au dossier. Prévoir les états « à examiner », « validé » et « refusé » pour permettre au responsable de prendre la décision finale.

- **Official requirement in English:** Persist comparison results in the dossier’s report and support the stated review states so an authorized human can decide.
- **Official acceptance criteria:** Separate criteria unavailable in the task and parent Story detail. Explicit behaviors are captured in the French description above.
- **[Recommendation] Implementation:** Build a structured report from A’s scores and mappings with traceable inputs, reasons and uncertainty. Persist the review outcome separately from the computed comparison and enforce role-scoped transitions.
- **[Recommendation] Completion check:** A matched dossier generates a report linked to its inputs and starts in « à examiner ». Authorized human actions can record « validé » or « refusé », with traceability. The model, candidate and unprivileged users cannot make those final transitions.
- **Dependencies:** [Distribution §7] A SA-71 → SA-72. [Recommendation] SA-70 supplies the dossier and corrected input. Confirm who can decide under the approved actor taxonomy.
- **[Distribution §4] Deliverable mapping:** Equivalence report ready for human review.

### SA-74 — Développer le service de préinscription

- **[Live] Owner, status and priority:** Ahmed Adam Boussarsar · To do · Medium.
- **[Live] Sprint and hierarchy:** SERVICES ET IA · SA-68 → SA-73 · Effectuer une préinscription et réserver un rendez-vous.
- **[Distribution §4] Estimate:** 7 h.
- **[Live] Proof and teacher feedback:** No proof submitted yet. No review yet.
- **[Live] Recorded history:** Created as To do (15d ago). 1d ago Assigned to Ahmed Adam Boussarsar by Ahmed Adam Boussarsar.

**[Live] Exact French description**

> Créer les API qui enregistrent les informations du candidat et la formation choisie, vérifient les champs obligatoires et permettent de sauvegarder un brouillon puis de soumettre la demande.

- **Official requirement in English:** Store candidate details and the selected program, validate mandatory fields, and support saving a draft and submitting the request.
- **Official acceptance criteria:** Separate criteria unavailable in the task and parent Story detail. Explicit behaviors are captured in the French description above.
- **[Recommendation] Implementation:** Reuse profile/catalog identifiers and candidate ownership. Separate draft save from validated submission so the agent can collect missing fields without accidentally submitting. Preserve consent where required by the broader workflow and return machine-readable validation details.
- **[Recommendation] Completion check:** An incomplete draft persists, missing fields block submission, a valid program and complete data permit the owned submission, and retrying a submitted action cannot create a duplicate.
- **Dependencies:** [Distribution §§4, 7] Reuses Sprint 1 auth/backend and feeds SA-76. [Recommendation] Validate program references against A’s catalog contract.
- **[Distribution §4] Deliverable mapping:** Protected pre-registration service with draft and submission paths.

### SA-75 — Développer la gestion des rendez-vous

- **[Live] Owner, status and priority:** Ahmed Adam Boussarsar · To do · Medium.
- **[Live] Sprint and hierarchy:** SERVICES ET IA · SA-68 → SA-73 · Effectuer une préinscription et réserver un rendez-vous.
- **[Distribution §4] Estimate:** 6 h.
- **[Live] Proof and teacher feedback:** No proof submitted yet. No review yet.
- **[Live] Recorded history:** Created as To do (15d ago). 1d ago Assigned to Ahmed Adam Boussarsar by Ahmed Adam Boussarsar.

**[Live] Exact French description**

> Créer les API pour enregistrer les créneaux disponibles, les consulter et confirmer un rendez-vous. Bloquer automatiquement un créneau lorsqu'il est déjà réservé.

- **Official requirement in English:** Expose APIs for creating availability, listing available slots and confirming an appointment. Automatically block a booked slot.
- **Official acceptance criteria:** Separate criteria unavailable in the task and parent Story detail. Explicit behaviors are captured in the French description above.
- **[Recommendation] Implementation:** Separate staff availability management and candidate booking permissions. Make reservation atomic under concurrent requests using database-backed uniqueness or an equivalent transactional guard. Treat cancellation, rebooking and notification policies as open decisions unless agreed separately.
- **[Recommendation] Completion check:** Authorized staff can publish a slot. A candidate can list and confirm a free slot. Two simultaneous requests yield one booking and one clear conflict, and the reserved slot is unavailable.
- **Dependencies:** [Distribution §§4, 7] Reuses backend/auth and feeds SA-76. [Recommendation] Reuse role-scoped resource checks and agree the slot/status contract before agent integration.
- **[Distribution §4] Deliverable mapping:** Availability and appointment booking APIs with collision protection.

### SA-76 — Permettre à l'agent d'accompagner ces démarches

- **[Live] Owner, status and priority:** Ahmed Adam Boussarsar · To do · Medium.
- **[Live] Sprint and hierarchy:** SERVICES ET IA · SA-68 → SA-73 · Effectuer une préinscription et réserver un rendez-vous.
- **[Distribution §4] Estimate:** 5 h.
- **[Live] Proof and teacher feedback:** No proof submitted yet. No review yet.
- **[Live] Recorded history:** Created as To do (15d ago). 1d ago Assigned to Ahmed Adam Boussarsar by Ahmed Adam Boussarsar.

**[Live] Exact French description**

> Connecter les outils de préinscription et de réservation à l'agent. Lui permettre de recueillir progressivement les informations, de présenter un récapitulatif et de demander confirmation avant l'enregistrement.

- **Official requirement in English:** Connect pre-registration and booking tools to the agent, collect information gradually, summarize the proposed operation and obtain confirmation before persisting.
- **Official acceptance criteria:** Separate criteria unavailable in the task and parent Story detail. Explicit behaviors are captured in the French description above.
- **[Recommendation] Implementation:** Collect only missing fields, refresh availability before confirmation and dispatch the exact confirmed operation through SA-63 and the existing backend service. Build one agent-driven scenario covering each tool.
- **[Recommendation] Completion check:** The agent asks for omitted data, presents a clear recap and waits. A refusal or no response causes zero writes. A confirmed request returns the actual service result. A stale slot offers an actionable next step.
- **Dependencies:** [Distribution §7] C SA-62/67 and B SA-74/75 → SA-76. [Recommendation] Route writes through SA-63.
- **[Distribution §4] Deliverable mapping:** Agent-guided pre-registration and reservation workflow.

### SA-79 — Développer l'entretien interactif

- **[Live] Owner, status and priority:** Ahmed Adam Boussarsar · To do · Medium.
- **[Live] Sprint and hierarchy:** SERVICES ET IA · SA-68 → SA-77 · Passer un entretien intelligent et recevoir un rapport de compétences.
- **[Distribution §4] Estimate:** 8 h.
- **[Live] Proof and teacher feedback:** No proof submitted yet. No review yet.
- **[Live] Recorded history:** Created as To do (15d ago). 1d ago Assigned to Ahmed Adam Boussarsar by Ahmed Adam Boussarsar.

**[Live] Exact French description**

> Permettre à l'agent de sélectionner ou générer les questions, de les poser successivement, d'enregistrer les réponses et de conserver la progression de l'entretien.

- **Official requirement in English:** Let the agent select or generate questions, ask them one at a time, persist answers and track interview progress.
- **Official acceptance criteria:** Separate criteria unavailable in the task and parent Story detail. Explicit behaviors are captured in the French description above.
- **[Recommendation] Implementation:** Use C’s bank and rubrics to pick track/level-appropriate questions. Store stable question and rubric identifiers with each turn. If generation is used, require a valid competency and associated scoring rubric. Keep progression in the application service.
- **[Recommendation] Completion check:** A targeted session asks questions sequentially, records each answer once and resumes at the correct point after reconnect. One candidate cannot access another candidate’s interview. Persisted answers and rubric identifiers feed SA-80.
- **Dependencies:** [Distribution §7] C SA-78 → SA-79. [Distribution §4] Build on C’s LLM service. [Recommendation] Agree the attempt and answer contract with SA-80.
- **[Distribution §4] Deliverable mapping:** Interactive, resumable interview or assessment session.

### SA-80 — Évaluer les réponses et générer le rapport

- **[Live] Owner, status and priority:** Ahmed Adam Boussarsar · To do · Medium.
- **[Live] Sprint and hierarchy:** SERVICES ET IA · SA-68 → SA-77 · Passer un entretien intelligent et recevoir un rapport de compétences.
- **[Distribution §4] Estimate:** 8 h.
- **[Live] Proof and teacher feedback:** No proof submitted yet. No review yet.
- **[Live] Recorded history:** Created as To do (15d ago); To do → In progress (1d ago); In progress → To do (1d ago). 1d ago Assigned to Ahmed Adam Boussarsar by Ahmed Adam Boussarsar.

**[Live] Exact French description**

> Comparer les réponses du candidat aux critères d'évaluation définis et produire une synthèse de son niveau, de ses points forts et de ses difficultés. Signaler les réponses impossibles à évaluer de façon fiable.

- **Official requirement in English:** Compare answers to established criteria and produce a summary of level, strengths and difficulties. Flag answers that cannot be assessed reliably.
- **Official acceptance criteria:** Separate criteria unavailable in the task and parent Story detail. Explicit behaviors are captured in the French description above.
- **[Recommendation] Implementation:** Use deterministic scoring for objective questions and constrained rubric-based evaluation for supported open questions. Keep rubric versions and score evidence. Record an explicit unassessable result and allow authorized review where needed.
- **[Recommendation] Completion check:** Fixtures produce expected competency results and a readable summary. Missing or ambiguous evidence is marked unassessable and excluded or handled according to the agreed aggregation rule. The report can be traced to the attempt and rubric.
- **Dependencies:** [Distribution §7] C SA-78 → SA-80. [Recommendation] SA-79 → SA-80 for recorded answers and rubric provenance.
- **[Distribution §4] Deliverable mapping:** Competency report with explainable scoring and unreliable-answer flags.

## 8. Explicit dependencies and cross-member hand-offs

These edges are explicitly listed in **[Distribution §7, Hand-offs between members]**. The individually opened records supply the functional context and actual assignee evidence in the hierarchy and verification sections.

| Producer | Consumer | Handoff and integration check |
|---|---|---|
| C · SA-45 chunks/embeddings | A · SA-46, SA-49 | Confirm embedding model and dimension, document/chunk identity and metadata, and indexing-compatible text/chunk shape. |
| A · SA-46 vector store | C · SA-53 | Confirm searchable data, query embedding compatibility and source metadata for stable references. |
| C · SA-54 LLM context | B · SA-55 | Agree answer/context output, source identifiers/labels and the insufficient-evidence signal. |
| C · SA-62, SA-67 tool calling and format | A · SA-65, SA-66 and B · SA-63, SA-76 | Agree tool identifiers, argument and result schemas, runtime caller context, policy rejection and confirmation handling. |
| A · SA-71 matching | B · SA-72 | Pass subject correspondences and scores. Agree how to represent uncertainty, method and missing evidence. |
| C · SA-78 question bank | B · SA-79, SA-80 | Supply questions and scoring criteria by field/level. Agree question types, rubric identity/version and competency mapping. |
| B · SA-74, SA-75 services | B · SA-76 | Share validated pre-registration and appointments operations with the agent tool layer. Reuse application services and policy enforcement. |

**[Recommendation]** Additional integration links are SA-44 → SA-45 (extracted text), SA-53 → SA-54 (retrieved passages), SA-55 → SA-57/58 (exercise end-to-end answer/source behavior where useful), SA-61 → SA-62 (architecture choice), SA-63 → SA-76 (authorization/confirmation), SA-70 → SA-72 (owned request and documents), and SA-79 → SA-80 (answers and rubric provenance). These are engineering dependencies derived from responsibilities. Keep equivalence attachments out of the public institutional RAG corpus.

### Dependency diagram

Solid arrows denote DOCX §7 hand-offs. Dotted arrows denote engineering recommendations.

**Grounded answers**

```mermaid
flowchart TD
  extract["SA-44 Extract text"] -.-> embed["SA-45 Embed passages"]
  embed --> index["SA-46 Vector store"]
  embed --> sync["SA-49 Indexing"]
  index --> search["SA-53 Search"]
  search -.-> ctx["SA-54 Ground LLM context"]
  ctx --> answer["SA-55 Answer and sources"]
```

**Agent tools and protected actions**

```mermaid
flowchart TD
  runtime["SA-62 / SA-67 Tool runtime and format"] --> catalog["SA-65 / SA-66 Catalog and orientation"]
  runtime --> guard["SA-63 Action security"]
  runtime --> guide["SA-76 Agent-guided services"]
  guard -.-> guide
  services["SA-74 / SA-75 Candidate services"] --> guide
```

**Equivalence and interview assessment**

```mermaid
flowchart TD
  intake["SA-70 Equivalence intake"] -.-> eq["SA-72 Review report"]
  match["SA-71 Subject matching"] --> eq
  rubric["SA-78 Questions and rubric"] --> interview["SA-79 Interactive interview"]
  rubric --> score["SA-80 Competency report"]
  interview -.-> score
```

## 9. Adam’s expected deliverables

| DOCX §4 deliverable | Record coverage | Suggested evidence for review |
|---|---|---|
| Answer API with sources | SA-55 | Example answer with grounded references and example insufficient-evidence response using the same contract. |
| Secured tool execution | SA-63 | Role/action matrix and demonstrations of denied anonymous or cross-account writes, confirmation, permitted execution and redacted audit trail. |
| Equivalence request file and decision report | SA-70, SA-72 | Candidate intake and preliminary report built from matching results, with uncertainty and a human review boundary. |
| Pre-registration service | SA-74 | A profile-backed submission that stores application data, consent, initial status and missing-field handling. |
| Appointment booking and management | SA-75 | Availability, booking confirmation and a conflict case. |
| Agent help through the procedures | SA-76 | A short transcript showing follow-up for missing fields and an explicitly confirmed, backend-executed action. |
| Interactive interview and competency report | SA-79, SA-80 | An interview sequence bound to the assessment profile, saved answers, justified scores and a candidate-facing report. |

Suggested evidence is for planning local tests/demo preparation. The live proof/feedback section is reported separately.

## 10. Recommended implementation order

1. **Agree three shared contracts early.** With C, fix the grounded answer/source schema and insufficient-evidence signal (SA-53/54/55), then the tool envelope/policy hook (SA-62/63/67). With A and C, define the smallest usable matching and interview rubric fixtures (SA-71/78).
2. **Deliver one grounded chat slice first.** Build SA-55 against fixtures and integrate when SA-54 is ready. Show one official answer and one justified abstention. Confirm with C that the same inputs can drive SA-57/58.
3. **Put execution controls in place before enabling writes.** Implement the SA-63 authorization/confirmation/audit boundary. In parallel, keep SA-70/74/75 to the validated service operations consumed by the AI flows. The DOCX puts these conventional foundations in days 1–3, with SA-55/63 integration in days 4–7.
4. **Prove the end-to-end agent path.** Implement SA-76 over SA-63/74/75 and C’s tool loop. Test a guest sign-in handoff, missing fields, explicit confirmation and a stale slot. Reuse catalog/orientation outputs from SA-65/66.
5. **Complete the two assessment flows.** Connect SA-70 and A’s SA-71 to SA-72. Connect C’s SA-78 to SA-79, then feed saved answers into SA-80. Demonstrate traceable human review or competency findings with representative fixtures.
6. **Run a joint AI demo and regression check.** Show sources, recommendation/tool reasoning, a blocked unauthorized action, one approved workflow and assessment output. Verify the role separation from Sprint 1. Keep the full dashboard and broader semester features outside this sprint’s work unless the Sprint 2 records call for a specific seam.

## 11. Risks, blockers and unresolved decisions

| Issue | Decision or effect |
|---|---|
| Index freshness and provenance | Agree on the authoritative publication state, document/version identifiers and re-index completion semantics. Superseded/unpublished content can otherwise distort grounded answers. |
| Reliable evidence | Choose quality checks and abstention rules with C. The backlog supplies no numeric relevance/faithfulness threshold. Include unanswerable, conflicting and superseded-source questions in evaluation. |
| Tool dispatch and concurrency | Fix the actor context, confirmation lifetime, replay handling and traces with C. Agree on appointment time zone, conflict semantics, cancellation rules and notification fallback. |
| Equivalence review ownership | Confirm permission for viewing the report, deciding outcomes and releasing results under the approved actor model. Agree normalization/score assumptions and treatment of missing data. Applicant transcripts should use private access-controlled storage and a separately agreed retention policy. |
| Interview scoring and report visibility | Agree supported tracks/levels, rubric versioning, human review for ambiguous open answers, visibility of applicant results and the distinction between the intelligent assessment and a staff-run appointment. |
| Sprint integration and ownership | Validate handoff payloads early with fixtures. Track estimates and actual live assignment differences using §12. Agree separately on interface breadth, file constraints, status vocabularies and whether an email/invitation integration is required for the pilot. |
| Historical baseline freshness | Sprint 1 and migration statements describe the supplied reference and its dated verification. Confirm current interfaces with their owners when implementation starts. |

## 12. Backlog and DOCX reconciliation

| Dimension | Finding |
| --- | --- |
| Coverage | The DOCX and the live hierarchy agree on four Epics, 28 task IDs and the Epic task split of 8 / 5 / 6 / 9. All DOCX task titles and Epic groupings were checked against the live hierarchy. |
| Priority convention | SA-41, SA-45 and SA-46 are High in both sources. Blank task priorities in the DOCX are Medium in the live records. SA-39 and SA-68 are High Epics. SA-51 and SA-59 are Medium. |
| Member A label | The DOCX uses “Member A (Gh)”. The current team mapping supplied by Adam identifies Member A as Afra Kout, displayed as “Afraa Kout” in VisioraAI. |
| Actual task assignments | Afraa Kout: 9 · khaled cherif: 10 · Ahmed Adam Boussarsar: 9. |
| Epic/Story responsibility | The DOCX planning leads are A for SA-39 and B for SA-68. All four live Epic and ten live Story Responsible fields show Unassigned. Individual task owners remain visible. |
| Estimates and dependencies | The estimates and explicit hand-offs come from DOCX §§3–7. No dedicated hour estimate or dependency field was visible in the individual task dialogs. |
| Ingestion input formats | The DOCX §5 deliverable describes text extraction for PDFs and web pages. Live SA-44 explicitly names PDF and DOCX and expects structure and incomplete-extraction handling. Confirm any web-page extractor as a separate interface or scope decision. |
| Interview scope | The DOCX §4 describes SA-79/80 mainly as UI and session flow calling C’s LLM. The live tasks explicitly require agent question selection or generation, progression, rubric-based assessment and flags for unevaluable answers. Live SA-78 additionally names tables and APIs for the question bank and rubrics. |
| Candidate-service UI scope | The DOCX §4 mentions endpoints and screens for SA-74/75. The live task descriptions specify APIs and business behavior. Any interface work beyond the seams needed to demonstrate these flows requires a separate scope decision. |
| Role wording | Live SA-40 and SA-72 use “responsable”. The approved four-actor model still governs access. Map official document administration and academic review to the appropriate role under that decision. |

All 28 task assignees match the allocation when its track labels are mapped to the current names using the user-confirmed Afra Kout ↔ live Afraa Kout spelling and ignoring capitalization differences.

## 13. Source traceability

| Source | Evidence used |
|---|---|
| [VisioraAI Team 04 backlog](https://www.visioraai.com.tn/teams/01a110c5-1e1a-7662-a910-a570e7158298/backlog) | Epic, Story and task dialogs. Parent chains derive from the Epic/Story child lists, Story Epic fields and task Parent titles. Record IDs are reproducible via backlog search. |
| [VisioraAI Sprints](https://www.visioraai.com.tn/teams/01a110c5-1e1a-7662-a910-a570e7158298/sprint) | Sprint-level metadata and progress. |
| [VisioraAI Members](https://www.visioraai.com.tn/teams/01a110c5-1e1a-7662-a910-a570e7158298/members) | Team roster and leader role, supplemented by the investigation brief’s A/B/C mapping. |
| [Sprint2_Task_Distribution.docx](https://chatgpt.com/library?file_id=libfile_87ab8abb21f48191ae97e19ec778ff76&account_id=personal) | §§1–2 continuity and scope; §§3–5 estimates, roles and deliverables; §6 priority/fairness; §7 scheduling and explicit hand-offs; §8 task coverage. |
| [Projet SmartCampus AI.pdf](https://chatgpt.com/library?file_id=libfile_38f32a27c6c481918d7b994bd39ccc99&account_id=personal) | pp. 1–4 original academic requirements, examples, proposed technologies and presentation. Its scope is indicative. |
| [SMART_CAMPUS_AI_ADAM_SOURCE_OF_TRUTH.md](https://chatgpt.com/library?file_id=libfile_3c97f84338f08191b1f10d1598758401&account_id=personal) | Structure and source method; Sprint 1 interfaces and historical baseline; approved 27 November actor/access decision. |
| Investigation request | Team-to-track mapping, current approved four-actor scope, AI-first ordering and read-only research boundary. |
| Preliminary Sprint 2 Markdown | Prior conversation confirms that a document-verified draft existed in a previous workspace. Its Markdown contents were unavailable in the current workspace and saved-file search. This report was reconstructed from the live records and the three accessible references. |

## 14. Final investigation verification

| Item | Scope verified |
| --- | --- |
| Authenticated session | Ahmed Adam Boussarsar, Team 04, SmartCampus AI, team leader. |
| Sprint | Opened the Sprints view and verified the displayed metadata in §5. |
| Epics | SA-39, SA-51, SA-59, SA-68 |
| User Stories | SA-40, SA-43, SA-47, SA-52, SA-56, SA-60, SA-64, SA-69, SA-73, SA-77 |
| Individual tasks | 28 individual dialogs opened. See row-by-row audit below. |
| Adam’s actual assignment | All nine verified directly in their Assignee fields. |
| Formal task criteria / dependency fields | Unavailable in inspected task details. Official behavior is preserved in the descriptions and explicit dependencies are traced to DOCX §7. |
| Proof and feedback for Member B | No proof submitted yet. No review yet. All nine records. |
| Sources and actions | Read-only UI investigation and document review. Zero changes to VisioraAI records, status, assignments or proof. GitHub and Neon were outside the investigation. |

| Task | Epic opened | Story opened | Actual assignee | Individual record | Status | Priority |
| --- | --- | --- | --- | --- | --- | --- |
| SA-41 | SA-39 | SA-40 | Afraa Kout | Opened | To do | High |
| SA-42 | SA-39 | SA-40 | Afraa Kout | Opened | To do | Medium |
| SA-44 | SA-39 | SA-43 | khaled cherif | Opened | To do | Medium |
| SA-45 | SA-39 | SA-43 | khaled cherif | Opened | To do | High |
| SA-46 | SA-39 | SA-43 | Afraa Kout | Opened | To do | High |
| SA-48 | SA-39 | SA-47 | Afraa Kout | Opened | To do | Medium |
| SA-49 | SA-39 | SA-47 | Afraa Kout | Opened | To do | Medium |
| SA-50 | SA-39 | SA-47 | Afraa Kout | Opened | To do | Medium |
| SA-53 | SA-51 | SA-52 | khaled cherif | Opened | To do | Medium |
| SA-54 | SA-51 | SA-52 | khaled cherif | Opened | To do | Medium |
| SA-55 | SA-51 | SA-52 | Ahmed Adam Boussarsar | Opened | To do | Medium |
| SA-57 | SA-51 | SA-56 | khaled cherif | Opened | To do | Medium |
| SA-58 | SA-51 | SA-56 | khaled cherif | Opened | To do | Medium |
| SA-61 | SA-59 | SA-60 | khaled cherif | Opened | To do | Medium |
| SA-62 | SA-59 | SA-60 | khaled cherif | Opened | To do | Medium |
| SA-63 | SA-59 | SA-60 | Ahmed Adam Boussarsar | Opened | To do | Medium |
| SA-65 | SA-59 | SA-64 | Afraa Kout | Opened | To do | Medium |
| SA-66 | SA-59 | SA-64 | Afraa Kout | Opened | To do | Medium |
| SA-67 | SA-59 | SA-64 | khaled cherif | Opened | To do | Medium |
| SA-70 | SA-68 | SA-69 | Ahmed Adam Boussarsar | Opened | To do | Medium |
| SA-71 | SA-68 | SA-69 | Afraa Kout | Opened | To do | Medium |
| SA-72 | SA-68 | SA-69 | Ahmed Adam Boussarsar | Opened | To do | Medium |
| SA-74 | SA-68 | SA-73 | Ahmed Adam Boussarsar | Opened | To do | Medium |
| SA-75 | SA-68 | SA-73 | Ahmed Adam Boussarsar | Opened | To do | Medium |
| SA-76 | SA-68 | SA-73 | Ahmed Adam Boussarsar | Opened | To do | Medium |
| SA-78 | SA-68 | SA-77 | khaled cherif | Opened | To do | Medium |
| SA-79 | SA-68 | SA-77 | Ahmed Adam Boussarsar | Opened | To do | Medium |
| SA-80 | SA-68 | SA-77 | Ahmed Adam Boussarsar | Opened | To do | Medium |
