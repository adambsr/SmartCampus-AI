# SA-62 — Sélection et appel des outils

Le routage de conversation propose les outils en lecture seule de SA-65/66 pour la recherche et les fiches de formation, les prérequis, l’orientation et les tarifs du catalogue. Activer `CATALOGUE_TOOLS_ENABLED=true` après l’intégration de SA-65/66 et la validation du modèle Ollama configuré. Le réglage est désactivé par défaut.

Le backend renvoie les questions sur les détails tarifaires, les comparaisons de barèmes et les échéances vers SA-57/58. Une demande explicite de tarifs du catalogue avec un seul code formation peut utiliser `get_tariffs`. Le backend contrôle le code et l’année fournis par le candidat et restitue les montants, unités et confirmations depuis le catalogue.

Le modèle choisit parmi les outils exposés. Le serveur vérifie l’autorisation de chaque appel, valide les arguments avec le schéma Pydantic de SA-65/66 et ajoute un identifiant d’appel au résultat. La boucle accepte au maximum deux tours de sélection et trois appels d’outils. Un profil à compléter conduit à une seule question ciblée. Les écritures et confirmations d’opérations relèvent de SA-63/76. Le futur réglage administratif SA-67 utilisera les mêmes identifiants d’outils.

Le backend ajoute en fin de réponse les URL HTTPS provenant des résultats et appartenant à IIT ou ISB. Ces liens font partie du texte conservé dans l’historique. Les citations des documents continuent d’utiliser les références SA-55. Aucune migration ne s’applique à cette intégration.

SA-63 ajoute la politique partagée, le contrôle des doublons d’arguments et des transactions courtes avant chaque inférence. Les limites et les six outils catalogue restent identiques. Les opérations protégées utilisent la confirmation durable décrite dans [SA-63](sa63-agent-security.md).

SA-76 ajoute une route candidat pour consulter des ressources privées et guider vers le formulaire sécurisé, sous les mêmes limites de deux tours et trois appels. Les actions métier passent ensuite par le dispatcher et la confirmation SA-63. Les identifiants stables et le raccordement SA-67 sont décrits dans [SA-76](sa76-agent-guided-actions.md).
