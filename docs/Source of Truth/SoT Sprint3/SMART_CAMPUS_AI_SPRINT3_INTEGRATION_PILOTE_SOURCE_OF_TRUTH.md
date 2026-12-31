# SmartCampus AI — INTÉGRATION PILOTE, source de vérité de planification

**Instantané :** 23 décembre 2026. **Équipe :** Team 04, Groupe 5 (Mharza). **Responsable de cette synthèse :** Ahmed Adam Boussarsar.

**Sources :** [backlog filtré sur le sprint](https://www.visioraai.com.tn/teams/01a110c5-1e1a-7662-a910-a570e7158298/backlog?sprint=01a25054-b580-7a73-8168-b88a7e605e52) ; [vue Sprints](https://www.visioraai.com.tn/teams/01a110c5-1e1a-7662-a910-a570e7158298/sprint). Tous les 3 epics, 6 stories et 13 détails de tâches ont été ouverts dans la session authentifiée. Le [document de répartition Sprint 2](https://chatgpt.com/library?file_id=libfile_87ab8abb21f48191ae97e19ec778ff76&account_id=personal) sert uniquement de contexte sur les compétences de l’équipe, pas de preuve d’affectation pour ce sprint.

**Convention :** `[Live]` = champ observé dans VisioraAI ; `[Proposition]` = choix d’organisation ou de validation proposé ici. Les titres et descriptions ci-dessous reproduisent leur sens et le libellé français du backlog (apostrophes typographiques uniformisées). Les propositions ne sont pas des critères d’acceptation officiels.

## 1. État officiel du sprint

| Champ | [Live] constat |
|---|---|
| Période | 7 au 27 décembre 2026 ; Active à la consultation |
| Périmètre | 3 epics, 6 stories, 13 tâches |
| Avancement | 0/13 Done ; 13 To do ; aucune preuve déposée ni retour enseignant sur les tâches ouvertes |
| Affectations | Les 13 tâches ont été affectées dans VisioraAI : Afraa Kout 5, Ahmed Adam Boussarsar 5, khaled cherif 3. Les epics et stories gardent leur champ Responsible Unassigned. |
| Priorité | Medium sur les 3 epics, les 6 stories et les 13 tâches |
| Dates/effort | La vue n’indique pas d’estimation horaire par tâche ; aucune estimation n’est présentée comme officielle |

**Attention.** Le compteur VisioraAI reflète les statuts administratifs au moment du relevé. Il ne permet pas de conclure qu’aucun écran ou service n’existe déjà dans Git. Les tâches Sprint 1/2 peuvent avoir livré des interfaces ou API réutilisables. Contrôler le dépôt avant d’ouvrir des chantiers en double.

## 2. Hiérarchie et descriptions [Live]

### SA-81 — Interface candidat et intégration des parcours métier

> Créer l’espace utilisé par les candidats et le connecter aux services déjà développés. Le candidat doit pouvoir discuter avec l’agent, découvrir les formations, effectuer ses démarches et consulter son rapport d’entretien.

Stories : SA-82, SA-85, SA-88. Avancement : 0/6.

#### SA-82 — Discuter avec l’agent sans compte puis s’identifier si nécessaire

> En tant que visiteur, je veux poser mes questions sans créer de compte, puis pouvoir m’identifier lorsque je commence une démarche personnelle afin de conserver une expérience simple et continue.

Tâches : SA-83, SA-84.

- **SA-83 — Développer l’interface de conversation.** Créer la page de chat permettant au visiteur d’envoyer des messages, de lire les réponses de l’agent et de consulter les sources utilisées. Afficher clairement les chargements, les erreurs et les demandes de précision. `[Live : To do, Adam, Medium]`
- **SA-84 — Ajouter la connexion progressive et la reprise du dialogue.** Permettre au visiteur de se connecter ou de créer un compte lorsqu’une démarche le nécessite. Avec son accord, associer sa conversation temporaire à son profil pour pouvoir poursuivre son parcours. `[Live : To do, Adam, Medium]`

#### SA-85 — Consulter les formations, les tarifs et les recommandations

> En tant que candidat, je veux consulter les formations de l’établissement, connaître les conditions et les tarifs, puis recevoir une orientation adaptée à mon profil afin de choisir un parcours d’études.

Tâches : SA-86, SA-87.

- **SA-86 — Créer les pages du catalogue et des tarifs.** Développer les écrans présentant les formations, les programmes, les prérequis, les frais de scolarité et les modalités de paiement. Récupérer les informations via les API existantes. `[Live : To do, Afra, Medium]`
- **SA-87 — Intégrer l’orientation personnalisée.** Permettre au candidat de renseigner son diplôme, son niveau et ses objectifs dans l’interface ou le chat. Afficher les formations recommandées, les raisons du choix et les informations complémentaires demandées par l’agent. `[Live : To do, Afra, Medium]`

#### SA-88 — Soumettre sa préinscription et choisir un rendez-vous

> En tant que candidat, je veux compléter ma préinscription et choisir une date de rendez-vous disponible afin de transmettre ma demande à l’établissement et organiser la suite de mes démarches.

Tâches : SA-89, SA-90.

- **SA-89 — Créer le formulaire de préinscription.** Développer un parcours affichant les informations obligatoires, la formation choisie et un récapitulatif avant soumission. Connecter le formulaire aux API de préinscription. `[Live : To do, Adam, Medium]`
- **SA-90 — Créer l’interface de réservation des rendez-vous.** Présenter les créneaux disponibles, permettre au candidat d’en choisir un et afficher la confirmation ou un message si le créneau n’est plus libre. `[Live : To do, Adam, Medium]`

### SA-91 — Dashboard de gestion pour le responsable

> Développer une interface d’administration permettant au responsable de mettre à jour les documents et les formations, de configurer les ressources de l’agent et de suivre les candidatures, les rendez-vous et les entretiens.

Stories : SA-92, SA-95. Avancement : 0/4.

#### SA-92 — Gérer les documents officiels et suivre leur indexation

> En tant que responsable, je veux importer, publier, modifier ou retirer les documents de l’établissement et suivre leur traitement afin que les réponses de l’agent reposent sur des connaissances toujours actualisées.

Tâches : SA-93, SA-94.

- **SA-93 — Créer l’interface de gestion documentaire.** Développer une page listant les documents avec leur catégorie, leur version et leur statut. Prévoir les actions d’importation, de modification, de publication et de retrait. `[Live : To do, Afra, Medium]`
- **SA-94 — Afficher le suivi des mises à jour de la base vectorielle.** Ajouter au Dashboard le statut de traitement de chaque document, les erreurs éventuelles et l’historique des mises à jour. Permettre au responsable autorisé de relancer un traitement échoué. `[Live : To do, Afra, Medium]`

#### SA-95 — Administrer le catalogue et suivre les dossiers des candidats

> En tant que responsable, je veux mettre à jour les formations, les conditions d’admission et les tarifs, choisir les ressources autorisées pour l’agent, et suivre les préinscriptions et les rendez-vous des candidats, afin de maîtriser les informations communiquées et de gérer chaque dossier.

Tâches : SA-96, SA-97.

- **SA-96 — Créer les écrans de gestion des formations et des tarifs.** Développer les formulaires permettant d’ajouter et de modifier formations, programmes, matières, prérequis, conditions d’admission et tarifs. Prévoir les statuts de publication et les dates de validité. `[Live : To do, Afra, Medium]`
- **SA-97 — Créer le tableau de suivi des candidats.** Développer les pages affichant les profils identifiés, les demandes de préinscription, leurs états et les rendez-vous programmés. Ajouter des filtres pour retrouver rapidement un dossier. `[Live : To do, Adam, Medium]`

### SA-98 — Intégration générale et validation de la version pilote

> Rassembler les interfaces candidat et responsable avec les services Backend, RAG et agentiques. Vérifier les principaux parcours de bout en bout et préparer une version du projet qui peut être démarrée et présentée.

Stories : SA-99. Avancement : 0/3.

#### SA-99 — Intégrer et valider l’application Smart Campus

> Assembler les interfaces et les services développés, puis vérifier qu’un candidat peut consulter les formations, dialoguer avec l’agent, effectuer ses démarches et passer un entretien, tandis que le responsable peut administrer les connaissances et suivre les dossiers.

Tâches : SA-100, SA-101, SA-102.

- **SA-100 — Connecter les interfaces aux services Backend et IA.** Vérifier la navigation, la connexion, les autorisations et les appels aux API depuis les espaces candidat et responsable. Uniformiser l’affichage des erreurs et les retours des services IA. `[Live : To do, Khaled, Medium]`
- **SA-101 — Tester les parcours complets de Smart Campus.** Exécuter les principaux scénarios réels : conversation et orientation, préinscription, réservation, équivalence, entretien et modification d’un document suivie de sa réindexation. `[Live : To do, Khaled, Medium]`
- **SA-102 — Préparer la version pilote et son guide de démarrage.** Préparer les paramètres nécessaires au lancement du projet, des données de démonstration et des instructions simples pour démarrer les services et présenter les principales fonctionnalités. `[Live : To do, Khaled, Medium]`

## 3. Répartition enregistrée et logique de continuité

Les 13 propriétaires ci-dessous sont maintenant enregistrés dans les fiches VisioraAI. La répartition reprend les trois tracks du document Sprint 2, plutôt que de repartir par écran.

| Membre | Tickets affectés [Live] | Suite des responsabilités Sprint 2 |
|---|---|---|
| Afra Kout (A ; VisioraAI : Afraa Kout) | SA-86, SA-87, SA-93, SA-94, SA-96 | Base documentaire, vector store et synchronisation → gestion documentaire et suivi d’indexation ; catalogue, orientation et correspondances → consultation et édition des formations/tarifs. |
| Ahmed Adam Boussarsar (B) | SA-83, SA-84, SA-89, SA-90, SA-97 | Frontend FastAPI/React, sessions, authentification et transfert consenti → chat/reprise ; SA-74/75/76 et sécurité → formulaires de démarches et suivi des dossiers. |
| Khaled Cherif (C ; VisioraAI : khaled cherif) | SA-100, SA-101, SA-102 | LLM/RAG, outil agent et évaluation → intégration IA/API, coordination de la recette de bout en bout et pilote reproductible. |

Le nombre de tickets (5/5/3) ne mesure pas la charge : SA-100/101/102 sont transverses et exigent des livrables des trois membres. Aucun temps par tâche n’est renseigné dans le backlog.

## 4. Focus Adam : livrables et preuve de fin [Proposition]

| Ticket | Concrètement | Démonstration / preuve suggérée |
|---|---|---|
| SA-89 | Réutiliser SA-74/SA-76 : sélection de formation, champs exigés, brouillon, récapitulatif et consentement avant soumission. | Une candidature passe de brouillon à soumise uniquement après l’action autorisée ; erreurs visibles. |
| SA-90 | Réutiliser SA-75/SA-76 : disponibilités réelles, choix du créneau, confirmation et gestion de conflit. | Une réservation produit un reçu fiable ; créneau devenu indisponible traité clairement. |
| SA-97 | Lister et filtrer les dossiers et rendez-vous selon le rôle et l’institution autorisés. | Un utilisateur non autorisé ne voit aucun dossier d’autrui ; filtres et états cohérents. |
| SA-83/84 | Réutiliser les conversations SA-55 et la session/transfert consenti SA-29 dans la page chat ; garder l’historique et les sources après connexion. | Parcours visiteur→candidat, citations, chargements et erreurs, sans transfert sans accord. |

## 5. Handoffs et ordre de travail [Proposition]

1. **Avant de coder :** faire l’inventaire du `preprod` actuel (écrans Sprint 1/2, API, migrations et flags). Se mettre d’accord sur la matrice de rôles : administration des sources/catalogue par `admin`, opérations d’entretien et rendez-vous par `interviewer` selon portée, données propres au `candidate`.
2. **Afra → Adam/Khaled :** contrats des documents, de la synchronisation, du catalogue et de l’orientation ; statuts de publication et relance. Adam fournit les contrats SA-74/75/76, autorisations, erreurs et transfert consenti à réutiliser dans SA-83/84/89/90/97.
3. **Khaled → Afra/Adam :** contrats des retours RAG/agent, configuration des outils et paramètres de démarrage. Une tâche UI ne crée pas implicitement de nouvel endpoint si le backend ne l’expose pas : relever les écarts.
4. **Tous → Khaled pour SA-101 :** Adam prouve chat/auth/démarches/suivi, Afra catalogue/orientation/document→index, Khaled RAG/agent/entretien et consolidation. Tester dans un environnement isolé puis documenter chaque résultat. SA-102 consolide les commandes et variables réellement validées.

## 6. Limites à garder visibles

- `[Live]` Les textes des stories parlent de consulter un rapport d’entretien et de configurer les ressources de l’agent, mais aucun ticket enfant dédié à ces écrans n’apparaît dans ce sprint. Inclure un contrôle d’intégration dans SA-100/101 ou demander un ticket explicite si des écrans nouveaux sont attendus.
- `[Live]` Les tâches n’ont pas d’acceptance criteria séparés dans les détails ouverts ; leurs descriptions sont la seule spécification observée.
- `[Proposition]` Les tests doivent couvrir les limites déjà connues du RAG, le comportement des fonctions sous flag, les droits, et la distinction entre réponses générées et actions réellement enregistrées.
- `[Live]` Les affectations ci-dessus ont été enregistrées et vérifiées dans les fiches des 13 tâches. Les champs Responsible des epics/stories restent Unassigned ; la source officielle reste VisioraAI.
