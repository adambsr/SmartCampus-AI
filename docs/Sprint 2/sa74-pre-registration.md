# SA-74 · Préinscription

Depuis **Mes candidatures**, un candidat choisit une formation et peut sauvegarder un brouillon avec un profil incomplet. Il peut reprendre le dossier, enregistrer ses modifications et confirmer séparément l’utilisation de ses données et la soumission. **Demande transmise** indique que la préinscription a été enregistrée pour examen.

## Contrat et règles

- Les opérations sont protégées par le JWT candidat. Le compte détermine le propriétaire et les identifiants inconnus ou appartenant à un autre candidat donnent la même réponse `404`. Les nouveaux schémas sont définis dans le [contrat OpenAPI](../Sprint%201/SA-5_OpenAPI.yaml).
- Le minimum proposé pour la soumission est le nom, l’adresse e-mail du compte, le niveau d’études actuel, une formation active et le consentement. Les informations académiques facultatives sont enregistrées dans le profil commun. Les conditions publiées du catalogue servent à comparer les informations disponibles à titre indicatif.
- Si l’établissement a configuré au moins une campagne, le candidat doit choisir une campagne ouverte dont les bornes inclusives couvrent la date en Tunisie. L’absence d’une borne laisse cette extrémité ouverte. Un établissement sans campagne configurée accepte les soumissions sans campagne.
- La sélection candidat–formation–campagne identifie le dossier, y compris sans campagne. La soumission enregistre les deux horodatages ensemble. Le déclencheur existant inscrit la création du brouillon et la transition `draft → submitted` avec l’identité du candidat. Une nouvelle tentative conserve l’état et les horodatages du dossier.
- SA-76 pourra réutiliser les opérations de `app.services.pre_registration` après authentification et confirmation. Les opérations prennent un acteur de confiance, et les réponses structurées fournissent les champs et les motifs à traiter. L’appelant gère la validation finale de sa transaction si la connexion possède déjà une transaction ouverte.

## Déploiement et vérification

La migration `0009_application_null_campaign` a été appliquée à la branche Neon par défaut. La vérification en lecture seule via `DATABASE_URL` du 8 décembre 2026 a confirmé les points suivants.

- La révision Alembic active est `0009_application_null_campaign`.
- L’index unique partiel `application_user_program_without_campaign_idx` est valide et actif sur `(user_id, program_id)` lorsque `campaign_id IS NULL`.
- Les cinq candidatures existantes sont présentes. Chacune conserve ses références vers un candidat, une formation et une campagne, avec un historique cohérent avec son statut.
- La contrainte de consentement `application_check` reste validée et appliquée. Le déclencheur `application_status_history` reste actif à la création et lors d’un changement de statut.

Les campagnes IIT et ISB 2026–2027 portent le statut `open`. Leur fenêtre du 1er mars au 1er octobre 2026 est expirée. La sauvegarde des brouillons reste disponible. La soumission sur Neon reste bloquée pour les deux établissements jusqu’à la mise en place des paramètres de campagne approuvés et fournis par Member A.

### Contrôle avant application dans un autre environnement

Coordonner la révision avec Member A et vérifier le head ainsi que l’absence de doublons sans campagne. La requête suivante compte les groupes à examiner sans afficher les identifiants.

```sql
SELECT count(*) FROM (
    SELECT 1 FROM application
    WHERE campaign_id IS NULL
    GROUP BY user_id, program_id
    HAVING count(*) > 1
) AS duplicate_groups;
```

Un résultat positif impose une décision sur les données avant l’application. La création de l’index prend un verrou qui bloque temporairement les écritures sur `application`. Prévoir un créneau adapté et utiliser des fixtures isolées avec des dates adaptées pour vérifier la soumission.
