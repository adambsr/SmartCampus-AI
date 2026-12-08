# SA-75 · Créneaux et rendez-vous

Le responsable des entretiens publie un créneau IIT ou ISB depuis **Créneaux et rendez-vous**. Le candidat ouvre **Prendre rendez-vous** depuis une candidature soumise, choisit un créneau et confirme sa réservation. Le rendez-vous apparaît dans **Mes rendez-vous** et dans le panneau du responsable qui a publié le créneau.

## Règles

- Les créneaux sont saisis en heure locale Africa/Tunis et stockés en `TIMESTAMPTZ`. Le début doit être dans le futur et la fin après le début. Deux créneaux qui se suivent peuvent partager une borne. Un responsable ne peut pas publier deux créneaux qui se chevauchent, même pour deux établissements différents.
- La réservation exige une candidature au statut `submitted`, avec une date de soumission et un consentement enregistré. Elle fait passer la candidature à `interview_scheduled`. Une candidature au statut `qcm_pending` suit son propre parcours. Les fenêtres de campagne s’appliquent à la soumission SA-74.
- Une candidature peut avoir un rendez-vous confirmé. Un créneau peut être réservé une fois. Un candidat peut avoir plusieurs rendez-vous à des heures distinctes. Une répétition de la même confirmation retourne les données originales, dont l’horodatage.
- L’accès à une réservation est limité à son candidat et au responsable propriétaire du créneau. Pour un dossier planifié par SA-75, seul le responsable assigné bénéficie de l’accès au profil lié à ce rendez-vous. Les dossiers historiques planifiés sans réservation SA-75 suivent la règle d’accès antérieure.

## API et transaction

Les cinq opérations sont décrites dans le [contrat SA-5](../Sprint%201/SA-5_OpenAPI.yaml). Les listes prennent `limit` et `offset`. La réservation exige une confirmation explicite et renvoie un conflit si le créneau a été pris entre l’affichage et la validation.

La publication verrouille le compte du responsable avant de contrôler les chevauchements. La réservation verrouille le compte candidat, la candidature et le créneau. Les contraintes uniques protègent le créneau et la candidature. La réservation et la transition sont validées dans la même transaction. Le déclencheur existant écrit l’historique au nom du candidat.

SA-76 pourra appeler `list_available_slots` et `confirm_appointment` dans `app.services.appointments` avec un acteur authentifié, après avoir présenté les options et obtenu la confirmation. L’appelant termine sa transaction si la connexion a déjà une transaction ouverte.

## Déploiement et vérification

La révision additive `0010_appointment_booking`, qui succède à `0009_application_null_campaign`, a été appliquée à la branche Neon par défaut. La vérification en lecture seule via `DATABASE_URL` du 8 décembre 2026 a confirmé les points suivants.

- La révision Alembic active est `0010_appointment_booking`. Les tables `appointment_slot` et `appointment` contiennent chacune zéro ligne.
- Les quatre clés étrangères vers `app_user`, `institution`, `appointment_slot` et `application` sont validées et appliquées. Les contraintes uniques portent sur `(interviewer_id, starts_at)`, `appointment.slot_id` et `appointment.application_id`.
- Les six index sont valides, dont l’index de recherche `appointment_slot_institution_start_idx` sur `(institution_id, starts_at)`. Les bornes du créneau sont des `TIMESTAMPTZ` obligatoires et la contrainte `ends_at > starts_at` est appliquée.
- Le bilan de référence est conservé. Les cinq candidatures sont liées à leurs campagnes et comptent seize événements d’historique. On retrouve une candidature dans chacun des statuts `draft`, `submitted`, `qcm_pending`, `interview_scheduled` et `enrolled`. Le déclencheur d’historique et la contrainte de consentement sont actifs.

Dans un autre environnement, appliquer le schéma avant de démarrer le backend SA-75, car le contrôle d’accès aux dossiers consulte les nouvelles tables. Aucun transfert de données historiques n’est requis.

Les tests PostgreSQL opt-in utilisent un serveur local jetable et des fixtures. Les dates expirées des campagnes IIT et ISB limitent la création de nouvelles candidatures soumises en production. La réservation SA-75 est disponible pour une candidature déjà soumise après déploiement.
