# SA-70 · Dossier de demande d’équivalence

Un candidat connecté choisit une formation active de niveau ingénieur depuis **Mes demandes d’équivalence**. Il peut déposer un relevé ou un descriptif, lancer l’extraction, corriger ou saisir les matières et confirmer les données enregistrées. La saisie manuelle peut être confirmée sans dépôt dès qu’une matière valide est présente. La préinscription et les campagnes d’admission relèvent de SA-74.

## Données et accès

Les routes de l’[API SA-5](../Sprint%201/SA-5_OpenAPI.yaml) se trouvent sous **Équivalence candidat**. Le compte authentifié détermine le propriétaire. Les opérations d’écriture sur un dossier existant exigent sa version courante. Une mutation effective invalide la confirmation et augmente la version une fois. Le candidat peut associer plusieurs pièces à une matière. Après remplacement, l’ancienne pièce reste téléchargeable par son propriétaire. Les références à cette pièce doivent être corrigées avant de confirmer.

La migration additive **0012_equivalence_dossier** suit **0011_document_management**. Les relations entre dossiers, pièces, matières et citations sont contrôlées par PostgreSQL. Le service Python **get_confirmed_equivalence_input** construit l’[entrée partagée SA-71](sa70-sa71-sa72-equivalence-contract.md) à partir de la version confirmée. Les décisions académiques restent du ressort de SA-72.

## Pièces et extraction

Les fichiers PDF et DOCX sont limités à 10 Mio par pièce et 20 fichiers par dossier, pièces remplacées comprises. Le traitement limite les PDF à 100 pages, les DOCX à 2 000 entrées et 50 Mio décompressés, et chaque appel au lecteur à 15 secondes. Le résultat de lecture SA-44 et l’extraction académique ont des états distincts. Une copie numérisée peut être remplacée ou complétée manuellement. Les valeurs ambiguës sont conservées comme éléments de preuve et restent non renseignées dans les champs structurés.

La proposition générique SA-5 couvre également les images, l’analyse antimalware et une politique de conservation. Les routes SA-70 couvrent les relevés et descriptifs PDF ou DOCX avec téléchargement privé en pièce jointe. L’analyse antimalware a été différée pour SA-70. Les pièces et leurs données restent hors de la base documentaire institutionnelle.

## Déploiement

- Configurer **EQUIVALENCE_STORAGE_DIR** sur un volume persistant réservé au compte de service. Monter le même volume pour tous les processus backend et le séparer de **DOCUMENT_STORAGE_DIR**. En développement, le dossier par défaut est **backend/storage/equivalence**.
- Pour activer l’analyse des blocs non structurés, configurer **EQUIVALENCE_OLLAMA_URL** sur Ollama en boucle locale ou sur l’hôte Docker local, avec le modèle **LLM_MODEL** installé localement. Bloquer les sorties externes du service Ollama. Sans ce réglage, les tableaux reconnus restent extractibles et la saisie manuelle reste disponible.
- Vérifier la persistance des fichiers après redémarrage, le téléchargement par le propriétaire et l’isolation entre comptes. En cas d’interruption pendant l’écriture, comparer les clés de stockage présentes en base aux fichiers du volume avant de supprimer un fichier sans référence. Effectuer ce contrôle hors des écritures concurrentes et respecter la politique de conservation approuvée.
- Les tests PostgreSQL s’exécutent uniquement sur une instance locale jetable avec pgvector, selon la procédure d’activation déjà utilisée pour les migrations. La migration partagée doit être autorisée séparément.
