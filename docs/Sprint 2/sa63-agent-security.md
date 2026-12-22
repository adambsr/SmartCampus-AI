# SA-63 — Sécuriser l’exécution des actions de l’agent

SA-63 ajoute une politique d’autorisation côté serveur et une confirmation durable à l’architecture hybride SA-61/62. Les six outils du catalogue et d’orientation restent les seuls outils exposés en production. Les adaptateurs métier et l’interface de confirmation relèvent de SA-76.

## Autorisation et limites

`agent_security.dispatch` reçoit un `TurnContext` construit par le backend. Il contient l’identité, le rôle, la session et la conversation vérifiés. Une nouvelle authentification et un contrôle de portée précèdent chaque invocation.

| Opération agent | Visiteur | Candidat | Responsable entretiens | Administrateur |
| --- | --- | --- | --- | --- |
| Six outils catalogue SA-65/66 | Oui | Oui | Oui | Oui |
| Consultation privée (adaptateur futur) | Non | Ressources propres | Non | Non |
| Préinscription, brouillon et rendez-vous (adaptateurs futurs) | Non | Ressources propres, avec confirmation | Non | Non |
| Décision d’équivalence et actions staff | Non | Non | Non | Non |

Les rôles professionnels conservent les autorisations de leurs API existantes. L’API de conversation privée exige le rôle candidat. Une configuration d’outil ne confère aucun droit sur un autre compte.

`catalog_tools.run_tool` conserve son contrat pour les six lectures publiques. Le registre `SCOPED_TOOLS` contient les futurs adaptateurs privés prédéfinis et reste vide en production SA-63. Une entrée `ScopedReadTool` appelle le service métier avec l’acteur de confiance et restitue une projection minimale validée par son `result_model` Pydantic explicite (`extra="forbid"`). Une entrée `ProtectedTool` définit un schéma strict, les rôles, la révision du contrat, une préparation en lecture et une exécution déterministe. Le serveur refuse les outils désactivés, inconnus ou interdits.

Conserver les deux tours de sélection et trois appels maximum de SA-62. Les doublons portent sur le nom et les arguments validés et normalisés, même avec un nouvel identifiant d’appel. Les appels refusés et invalides comptent dans le budget. Les appels protégés produisent un `PreparedAction` interne.

## Transactions et confirmation durable

Les transactions de lecture, de préparation et d’autorisation se terminent avant le prochain appel au modèle. Le backend vérifie l’état `IDLE` de Psycopg aux frontières d’inférence catalogue, agent et RAG. Le pool et le sémaphore existants sont conservés. La persistance finale SA-55 reste atomique avec contrôle du dernier message et des citations.

Pour une préparation protégée ou une écriture de conversation candidate, l’ordre des verrous commence par le compte candidat (`FOR UPDATE`), puis la session de compte, la conversation, la confirmation et les ressources métier. Les services SA-74 et SA-75 conservent leur ordre interne. La liaison SA-29 verrouille le compte puis la session visiteur et sa conversation. Les savepoints métier restent volontairement inclus dans la transaction de confirmation.

Le serveur sauvegarde le récapitulatif déterministe et la confirmation avec l’échange, après revalidation. Une seule confirmation `pending` existe par conversation. Un nouvel échange validé annule la confirmation précédente. Un rollback conserve l’état antérieur.

La confirmation est liée au compte, à la session, à la conversation, aux messages, à l’identifiant et à la révision de l’outil, aux arguments et à l’instantané métier. Sa durée est de dix minutes selon l’heure réelle de PostgreSQL. Le rafraîchissement du JWT dans la même session conserve l’accès. Un autre compte ou une autre session ne peut confirmer ni annuler la proposition.

```mermaid
stateDiagram-v2
    [*] --> pending
    pending --> executed: opération validée et commit
    pending --> cancelled: annulation, nouvel échange ou politique modifiée
    pending --> expired: délai dépassé
    pending --> failed: préconditions ou opération métier en échec
```

Vérifier `clock_timestamp()` après les verrous, après la revalidation métier et après l’exécution métier. Annuler les effets provisoires si le délai est dépassé. Les erreurs métier attendues annulent le savepoint, enregistrent l’état terminal dans la transaction extérieure, puis produisent l’erreur HTTP après le commit. Une erreur inattendue annule l’opération et son reçu. Aucun appel à Ollama ne se déroule dans cette transaction.

## API et confidentialité

`POST /api/v1/candidates/me/conversations/{conversation_id}/actions/{confirmation_id}/decision` attend `{"decision":"confirm"}` ou `{"decision":"cancel"}`. Le Bearer de compte candidat est obligatoire. Les autres champs sont refusés. La réponse `201 CandidateMessageExchange` contient l’échange et la propriété facultative `protected_action` de l’assistant. Le GET de conversation candidat restitue l’état actuel de l’action.

| Champ de `protected_action` | Contenu |
| --- | --- |
| `id`, `tool_name` | Confirmation et outil prédéfini |
| `status`, `expires_at`, `can_decide` | État, échéance et possibilité de décision pour cette session |
| `recap` | Récapitulatif présenté |
| `outcome_code`, `outcome` | Code et référence métier autorisés |

Un résultat `executed` est disponible après commit. Une décision répétée ou expirée reçoit `409`. Une précondition métier échouée conserve son code stable. Un identifiant appartenant à un autre compte ou une autre session reçoit `404` sans modification de l’action. Les réponses de conversation candidate et de confirmation utilisent `Cache-Control: private, no-store`.

Les arguments et l’instantané restent côté serveur et sont effacés lors d’une transition terminale. Les messages de proposition et de décision sont exclus de l’historique fourni au modèle. Le texte ordinaire saisi par le candidat reste une entrée conversationnelle SA-55/66. SA-76 doit recueillir les champs sensibles par des interfaces adaptées, puis restituer les informations nécessaires au récapitulatif. Les consultations privées doivent définir une projection explicite des champs autorisés.

Le frontend SA-76 affichera `protected_action.recap`, utilisera `can_decide`, transmettra uniquement la décision et l’UUID, puis rechargera le statut après conflit ou perte de réponse. Seul un reçu typé `executed` établit l’exécution. Le texte génératif ordinaire reste soumis aux limites du modèle. Une réponse textuelle « oui » ne déclenche aucune écriture métier.

## Migration et audit

`0019_agent_action_confirmation` succède à `0018_equivalence_report`. Elle ajoute une table, l’index unique partiel des confirmations en attente et les clés composites liant compte, session, conversation et messages de rôle correct. Aucun remplissage historique n’est requis. Les contraintes contrôlent la cohérence des états, horodatages et résultats. La construction des index uniques supplémentaires demande de coordonner le verrou DDL au déploiement.

La table conserve les états terminaux et les résultats publics. Les journaux applicatifs enregistrent les événements de politique et de cycle de vie avec des identifiants internes et codes stables. Ils excluent tokens, arguments bruts et données privées de profil. Le succès est journalisé après commit. SA-74/75 continuent à alimenter `application_history` avec l’acteur réel.

Déployer le schéma avant le backend. En cas de retour du backend à la version antérieure, conserver la table pour préserver les traces. Un downgrade supprimerait la table et ses contraintes de rattachement ; cette opération nécessite une décision séparée. La politique générale de conservation des traces reste à définir au niveau du projet.

## Contrats de raccordement

**Khaled — SA-67**

`agent_security.enabled_tool_names()` fournit le point de filtrage des identifiants prédéfinis. La configuration doit réduire cet ensemble et celui des sources officielles autorisées. Le dispatcher vérifie l’intersection du registre, de la disponibilité, du routage et du rôle. `protected_spec` relit la disponibilité après la revalidation métier. Le futur fournisseur de configuration persistante devra garantir une lecture cohérente avec la transaction d’exécution (version ou verrou de configuration). Les restrictions de sources doivent préserver la publication, la version et les citations SA-55.

**Adam — SA-76**

Enregistrer les adaptateurs privés avec schéma Pydantic strict, rôles, révision, préparation et exécution. La préparation et la revalidation utilisent les services existants et verrouillent les ressources nécessaires dans l’ordre documenté. Le récapitulatif et l’instantané doivent contenir le périmètre exact (formation, campagne, consentement ou créneau et horaire Africa/Tunis). `ActionPreview.expected_state` doit être sérialisable en JSON et comparable après relecture PostgreSQL. Une modification de ce périmètre exige une nouvelle proposition. Le gestionnaire d’exécution appelle le service métier sur la connexion fournie, sans commit interne ni effet externe non transactionnel. Il renvoie `ActionOutcome` avec code et référence limités. Les tests SA-63 utilisent des adaptateurs synthétiques branchés sur SA-74/75.

## Vérification du 22 décembre 2026

Les vérifications ont utilisé PostgreSQL 18.7 avec pgvector dans un conteneur jetable exposé uniquement en boucle locale. Les tests de migration utilisaient une base vide et des schémas isolés ; les tests historiques du catalogue utilisaient une base distincte amorcée à la révision `0010`, puis migrée jusqu’à `0019`. Les tests documentaires et catalogue synthétique utilisaient une autre base vide migrée à `0019`. Les cibles de connexion étaient limitées aux bases locales de cette session.

| Vérification | Résultat |
| --- | --- |
| Suite SA-63 ciblée finale | 27 réussites |
| Suite backend et migrations avec PostgreSQL local | 548 réussites, 48 ignorés |
| Suite hors connexion avant les trois derniers cas PostgreSQL | 455 réussites, 138 ignorés |
| SQL hors ligne et migration réelle `0018` → `0019` | Réussis |
| Confirmation concurrente, rejeu, annulation et expiration sous verrou | Réussis |
| Typecheck, lint et compilation frontend | Réussis |

Les 48 cas ignorés dans la suite locale concernent les parcours opt-in avec Ollama réel (SA-53/54/57). Les premières exécutions ont révélé un environnement Python incomplet, des doubles de test sans état transactionnel, un répertoire temporaire inaccessible et la nécessité d’amorcer les fixtures historiques avant le changement de schéma des passages SA-46. Ces problèmes ont été corrigés pour la vérification finale. Aucun test en écriture et aucune migration sur Neon n’ont été effectués.

Une confirmation expirée est rejetée à la lecture et à la décision. Son état physique et le nettoyage de ses arguments sont effectués lors du traitement de la décision ou d’un nouvel échange. Il reste à définir la politique de purge des confirmations expirées jamais reprises et de conservation des traces.

SA-76 raccorde les neuf adaptateurs métier et l'interface de décision au contrat ci-dessus ; voir [le contrat SA-76](sa76-agent-guided-actions.md). Le drapeau `GUIDED_ACTIONS_ENABLED` réduit uniquement ces adaptateurs et est revérifié à l'exécution. Les six outils publics restent disponibles selon leur propre réglage.
