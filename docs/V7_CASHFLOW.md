# Flow V7 — Calcul du disponible par compte

Première étape de développement après les ateliers 1 à 10. Le module
`app/cashflow_v7.py` est isolé. La V6.6.10 continue de servir les écrans.
Aucune route, migration, écriture ou nouvelle dépendance. Pour revenir au
comportement V6, aucune action sur la base de données n'est nécessaire.

## Contrat de lecture

`calculate_cashflow(snapshot)` traite un seul compte en centimes d'euro.
Le producteur doit fournir un solde qui inclut exactement une fois toutes
les écritures passées, un jour de décision explicite et une attestation
de rapprochement. Une ligne en attente n'est jamais déjà incluse dans le solde.
Les dates sont des jours bancaires locaux. Aucun montant ne provient de
l'horloge du serveur.

- `source_id` désigne une occurrence stable sur le compte. Le producteur doit
  rapprocher les différentes sources avant calcul. Deux achats identiques ont
  deux identifiants. Deux copies identiques avec le même identifiant comptent
  une fois. Deux états contradictoires bloquent le calcul.
- `planned` réserve une sortie. Pour un crédit, seul le scénario prévisionnel
  change. Une sortie en retard reste due immédiatement. Un crédit en retard
  est exclu jusqu'à confirmation d'une nouvelle date.
- `posted` est déjà dans le solde. Pour une dépense `variable` datée
  d'aujourd'hui, seule la partie du budget quotidien encore inutilisée reste
  à prévoir. Un achat en plus relève de `commitment`.
- `proposed` et `cancelled` n'ont aucun effet. Une cible d'épargne seule
  ne constitue pas un ordre de virement.
- Les virements sont signés du point de vue du compte. L'autre jambe est
  exclue. Les versements d'épargne et les investissements gardent leur nature.
  Si le PEA est alimenté via un autre compte, seul le complément vers ce
  compte est réservé sur le compte payeur.

La fenêtre inclut le jour de décision et se termine au plus tardif des trois
repères suivants, fin du mois, trentième jour inclus et prochain salaire ou
revenu de remplacement annoncé. Ne pas déduire une date de salaire de
l'historique sans validation. Une entrée exceptionnelle ne prolonge pas la fenêtre.
Au-delà de 366 jours le calcul quotidien est bloqué.

Un solde absent de date, futur, de plus de sept jours ou non rapproché, une
couverture insuffisante ou une contradiction donnent un statut explicite
avec `projection=None`. Aucun montant de secours. Les erreurs de type ou de
signe lèvent `ValueError` et doivent être traitées avant affichage.

## Lecture des résultats

| Champ | Sens |
| --- | --- |
| `remaining_cents` | Solde moins sorties restantes et réserve. Peut être négatif. |
| `daily_budget_cents` | Reste positif divisé par le nombre de jours inclus, arrondi vers le bas. |
| `margin_cents` | Reste après vie courante, signé. |
| `extra_purchase_cents` | Partie positive de la marge, hors crédits futurs. |
| `month_end_cents` | Clôture conditionnelle du mois civil, réserve comprise. |
| `month_end_without_credits_cents` | Même clôture sans crédits futurs. |
| `low_cents`, `low_on` | Minimum de la fenêtre incluant les débits avant crédits du même jour. |
| `days` | Échéances avec identifiants, débits, vie courante, crédits et soldes quotidiens. |

Le résultat est une simulation conditionnelle. Le calcul ne vérifie à lui seul
ni l'exhaustivité d'un relevé, ni la qualité du rapprochement fourni.

## Reproduction F01 à F07

Depuis la racine du dépôt, sur données fictives uniquement.

```sh
python -m unittest discover -s tests -p test_cashflow_v7.py -v
```

La comparaison appelle la trajectoire V6 avec une fenêtre explicite du 1er au
31 janvier 2027 sur SQLite en mémoire, en lecture seule après construction des
données. La V7 reçoit les mêmes occurrences sous forme normalisée. Les tests V6
utilisent les sorties datées dans `planned_transactions`, en conservant les types
`commitment`, `transfer` et `saving`. Aucun historique variable n'est fourni à la V6.
La V7 reçoit un budget explicite de 15 € par jour.

| Cas de référence | Résultat et interprétation |
| --- | --- |
| F01 | V6 total 2 710 €. Les charges retenues valent 390 €. La V7 inclut aussi 1 350 € de virements et 600 € d'épargne confirmée. Reste de 760 €, puis 295 € après 465 € de vie courante. |
| F02 | Après débit d'un virement réservé de 1 200 €, le total V6 passe à 1 510 €. Le reste V7 conserve sa valeur de 760 €. |
| F03 et F04 | Un achat supplémentaire de 100 € ramène le plafond à 195 €. Une dépense courante de 10 € laisse le plafond à 295 €. |
| F05 | La confirmation du salaire remplace le crédit prévu. La clôture reste à 3 795 €. |
| F06 | Avec 2 600 € à l'ouverture, solde nul le 20 janvier, premier découvert le 21, minimum de −160 € et clôture de 2 995 €. |
| F07 | Les deux versions masquent un montant fondé sur un solde trop ancien. |

Le total V6 et le plafond supplémentaire V7 ont des définitions différentes.
L'écart ne mesure pas une erreur sur un compte réel. Un cas distinct teste
100 € au départ, un débit de 160 € et un crédit de 300 € le même jour. Les
deux clôtures valent 240 €. Le minimum V6 est de 100 € après agrégation par
jour, le minimum V7 de −60 € en appliquant les débits en premier.

## Comparaison SQLite en lecture seule

L'adaptateur `app/cashflow_v7_sqlite.py` accepte un fichier existant, un compte,
une date, un budget quotidien en centimes et deux éléments de contrôle explicites.
Il ouvre une connexion SQLite en mode `ro`, active `query_only` et lit les deux
moteurs dans la même transaction. Aucun appel à l'initialisation du schéma, aucun
accès implicite à la base de l'application. Les routes et la PWA restent en V6.

### Tests sans données personnelles

Depuis la racine du dépôt, cette commande exécute les deux modules V7 et
construit ses propres bases temporaires.

```sh
python3 -m unittest discover -s tests -p 'test_cashflow_v7*.py' -v
```

### Utilisation sur un jeu de données isolé

Exemple pour une copie fictive ou anonymisée autorisée. Les valeurs sont
illustratives et la copie n'est pas livrée. Ne pas utiliser le fichier de production.

```sh
python3 -m maintenance.compare_cashflow_v7 \
  --db ./fixture.sqlite --account-id 1 --as-of 2027-01-01 \
  --daily-cents 1500 --covered-until 2027-01-31 --reconciled
```

- `--reconciled` atteste que les débits et crédits passés sont déjà dans le
  solde, sans doublon. Le programme ne peut pas déduire ce fait de la seule
  présence d'une date bancaire.
- `--covered-until` indique le dernier jour dont toutes les échéances sont
  connues, y compris les impôts, les paiements fractionnés, les engagements
  antérieurs encore dus et les éventuelles fins de série. Ne pas déclarer
  une couverture supérieure à celle vérifiée.
- Sans ces contrôles, aucune recommandation. Par défaut, la sortie se limite
  aux statuts. `--details` ajoute les montants, dates et identifiants techniques
  à conserver localement. Les libellés bancaires sont exclus du rapport.
- Un code retour 0 signifie que les deux projections sont comparables.
  Il ne signifie ni égalité des montants ni certification financière.

### Règles de lecture

| Source | Traitement |
| --- | --- |
| Comptes et paramètres | Un seul compte actif en euros inclus dans le disponible. Une réserve de sécurité de cycle positive remplace la réserve générale. |
| Échéances | Une ligne par identifiant. Un lien de paiement valide écarte la réservation au profit du solde observé. Un lien absent sur une échéance marquée rapprochée bloque le calcul. |
| Récurrences | Fréquences de la V6, ancrage obligatoire hors mensualités. Matérialisation à partir du mois courant. Une récurrence débitrice non vérifiée bloque le résultat. Un crédit récurrent non confirmé ne crée aucun salaire. |
| Réserves de cycle | Les engagements actifs confirmés sans date sont placés au début du mois concerné ou au jour de décision si le mois a commencé. Un changement de réserve future non modélisé bloque la comparaison. |
| Vie courante | Les débits variables confirmés du jour déjà intégrés au solde consomment leur enveloppe. Les transferts et les lignes rapprochées d'une échéance n'y sont pas imputés. |
| Objectifs | Une cible ou une allocation comptable ne crée pas de virement. Le débit doit être matérialisé sur le compte payeur. |

### Lecture des écarts

La V6 reçoit le même horizon explicite que la V7. Le scénario V6 comparé
est `realistic`. Le champ `month_end_bridge_cents` sépare l'effet des entrées,
des débits et du budget variable. La somme de ces effets doit reconstituer
la différence de clôture au centime. La V6 applique son rythme historique
à partir du lendemain. La V7 applique le budget saisi dès le jour courant.
Le cas F01 donne donc −46 500 centimes sur les dépenses variables si la V6
ne dispose d'aucun historique. Ce montant est indépendant de l'écart de
−195 000 centimes sur les virements et l'épargne du calcul de disponibilité.

Si la V6 agrège des opérations d'autres comptes, `different_account_scope`
supprime le comparatif et conserve uniquement la lecture du compte V7.
Si deux lignes semblent représenter la même charge sans preuve suffisante,
`possible_payment` ou `overlapping_sources` renvoie les identifiants à revoir,
sans montant disponible. Le rapprochement heuristique ne constitue pas une
preuve de paiement. La lecture ne corrige jamais une écriture.

### Échéances planifiées en double

Deux identifiants différents peuvent provenir d'une double saisie. Dans
le périmètre de la projection, la V7 groupe les échéances encore dues
par compte, date d'origine, montant signé et libellé normalisé (casse et
espaces). Une différence de catégorie ne suffit pas à les distinguer.
Les dates proches et les montants voisins ne sont pas assimilés.

1. Le statut `possible_duplicate_plan` suspend le comparatif et les montants.
   Avec `--details`, `review_ids` indique le premier groupe à contrôler
   localement, par exemple `["planned:12", "planned:13"]`.
2. Si les deux paiements ont chacun un justificatif distinct, ajouter
   `--distinct-plans 12 13` à la commande sur la même copie vérifiée.
   Les deux lignes sont alors comptées. Répéter l'option pour chaque
   groupe confirmé. Le rapport détaillé conserve ces décisions dans
   `assumptions.distinct_plans` pour cette exécution uniquement.
3. Si une ligne est une copie ou si un doute persiste, laisser le calcul
   bloqué. Aucune ligne n'est fusionnée ou supprimée. Le contrôle
   `invalid_distinct_plans` rejette une liste partielle, inconnue ou répétée.

La confirmation ne neutralise ni les contrôles de rapprochement, ni ceux
des récurrences. Elle ne modifie ni la base ni le comportement de la V6.
Une même erreur dans les deux moteurs peut laisser leur écart inchangé.

### Étape 4 — Simulation locale à partir d'une sauvegarde fermée

Sur le Pi, depuis le clone de test, utiliser uniquement une sauvegarde
autorisée et indépendante produite par `maintenance/backup_flow_database.py`.
Le fichier source reste confidentiel. Ne jamais le joindre au rapport.
Exemple fictif avec une date de référence correspondant au jour de la copie.

```sh
python3 -m maintenance.replay_cashflow_v7 \
  --backup "$HOME/flow-finance-backups/flow-20270101-120000-000001.db" \
  --as-of 2027-01-01
```

Le programme refuse `flow.db`, les liens de fichier et les fichiers avec
journal associé. Il ouvre la sauvegarde fermée en lecture seule, vérifie
`quick_check` et construit en mémoire les seules tables utiles à cette
simulation. Il ne charge aucun document, nom de compte ou paramètre libre.
Les libellés et les identifiants sont remplacés, le calendrier est décalé
de 28 ans et les montants sont fictifs. L'égalité des montants et leur
signe sont conservés. Le fichier est fermé avant l'appel des deux moteurs.
La base de test reste en mémoire et ne doit pas être exportée. La forme
du calendrier et les groupes de paiements peuvent rester reconnaissables.

Le mode `synthetic_only` suppose, pour l'exercice uniquement, un calendrier
complet sur 365 jours, un solde rapproché et 15 € par jour. Il conserve
l'âge du solde. Une date manquante, future ou trop ancienne bloque l'essai.
Il n'existe aucune option d'affichage des données détaillées.

- `compared` et `bridge=balanced` indiquent que les composantes reconstituent
  l'écart de clôture sur le scénario fictif. Le code de sortie vaut zéro.
- `differences` indique les indicateurs différents. `components` identifie
  les effets sur la clôture (entrées, débits ou vie courante).
- Tout autre statut demande une vérification et renvoie le code 1. Ne pas
  antidater le test pour contourner `stale_balance`.

Ce contrôle structurel ne valide ni les montants du compte ni l'exhaustivité
des échéances. Les rapprochements par fragments de libellé, les tolérances
sur les montants et la détection de certains commerçants peuvent changer.
Les objectifs purement comptables sans flux et la prédiction de salaire
par fiches de paie sont hors périmètre de cet horizon explicite.

### Étape 5 — Contrôle des écarts sur la simulation

Le rapport conserve `bridge` pour la clôture. La valeur `daily_balances=checked`
indique que chaque clôture quotidienne a été recalculée à partir des flux des
deux modèles. Les soldes avant crédits de la V7, les deux minima et la
décomposition du disponible ont également été vérifiés au centime. Un
désaccord interrompt la comparaison. Les règles de sélection des opérations
et les données d'entrée restent celles des deux moteurs.

Le champ `drivers` affiche uniquement les effets non nuls, sans date, libellé,
montant, sens de variation ni identifiant.

| Indicateur | Effets possibles |
| --- | --- |
| `remaining` | `planned_and_cycle` pour les échéances et engagements de cycle, `recurring` pour les récurrences, `reserves` pour la protection, `zero_floor` pour le minimum de zéro appliqué par la V6. |
| `low` | `scheduled_flows` pour les flux datés, `living` pour la vie courante, `intraday` pour le passage des débits avant les crédits. |
| `month_end_debits` | `planned`, `recurring` et `cycle` pour les écarts nets de débits du mois, selon leur origine. |

Pour le minimum, le calcul remplace successivement les flux, le budget
quotidien puis l'ordre intrajournalier. L'attribution dépend de cet ordre.
Des écarts peuvent se compenser. Un virement dû en janvier peut réduire le
disponible sur 30 jours dès décembre sans changer la clôture de décembre.

**Limite de la simulation.** Les montants fictifs sont affectés dans l'ordre
de lecture. Une réserve peut alors dépasser le solde fictif et produire
`zero_floor` même si le solde d'origine dépasse la réserve. Aucune conclusion
sur la solvabilité, le sens ou le montant réel des écarts ne découle de cet essai.

### Diagnostic des récurrences avant toute saisie

Ajouter `--check-recurrences` à la commande de simulation locale, sans
`--observe-balance`. Le diagnostic lit les métadonnées des débits récurrents
actifs sur le seul compte admissible, hors détections rejetées. Il ne demande
aucun solde et ne calcule aucune projection. Le mode `--observe-balance`
effectue aussi ce contrôle avant la saisie et s'arrête si une ligne bloque.

Le rapport `recurrence_check` indique le nombre de lignes distinctes bloquées
dans `blocked`. Les motifs peuvent se cumuler sur une même ligne.

| Champ | Contrôle local |
| --- | --- |
| `detection_pending` | Détection en attente de validation. |
| `manual_review` | Série marquée `manual` dont le calendrier doit être confirmé localement. |
| `validation_required` | Statut métier hors des valeurs admises par le moteur. |
| `missing_last_seen` | Dernière observation absente sur une série automatique acceptée. |
| `invalid_last_seen` | Date de dernière observation illisible. |
| `stale_last_seen` | Dernière observation au-delà de `threshold_days`, actuellement 45 jours. |
| `stale_quarterly_or_yearly` | Sous-ensemble du motif précédent dont le rythme peut expliquer le délai. |

Une série ancienne peut correspondre à un historique incomplet. Vérifier
les relevés et la périodicité avant toute décision. Aucune charge n'est
validée, désactivée ou supprimée par le diagnostic. `unverified_recurrence`
renvoie le code 1. `recurrences_clear` renvoie le code 0 et ne certifie
ni la fraîcheur du solde ni l'exhaustivité du calendrier.

### Cas d'un seul débit mensuel manuel

Le statut `manual` ne prouve ni le paiement ni la poursuite d'une série.
Si le seul blocage correspond à un débit mensuel manuel déjà identifié,
ajouter `--review-manual` à la commande de simulation. Avec un solde périmé,
combiner cette option avec `--observe-balance`. Quitter en cas de doute
sur le compte, le montant de la série, sa fréquence ou le premier débit dû.

- Saisir la date de la **première échéance encore due** au format AAAA-MM-JJ.
  Elle peut être passée dans le mois de référence. Une échéance impayée de
  ce mois reste réservée. Si le mois est déjà payé et intégré au solde,
  saisir la prochaine échéance du mois suivant. Les suivantes conservent
  le jour habituel de la série.
- Saisir `FIN` uniquement si la série a cessé et qu'aucune dette ne subsiste.
  Une saisie vide interrompt la simulation.

La simulation rejette une origine automatique contradictoire, une validation
métier insuffisante ou plusieurs lignes bloquées. Les contrôles de doublon
et de paiement potentiel restent actifs. Les deux moteurs reçoivent le même
calendrier fictif. Le champ `manual_schedule=reviewed_for_simulation` signale
ce choix sans en révéler le détail. Il n'est jamais enregistré dans Flow.
La saisie ne démontre donc pas comment la V6 en production traite la ligne.

### Observation locale si le solde de la sauvegarde est périmé

Le mode par défaut reste bloqué sur `stale_balance`. Pour comparer les moteurs
avec une nouvelle observation, reprendre la commande de simulation locale
avec `--observe-balance` dans un terminal privé. Utiliser uniquement le solde
comptabilisé du compte suivi, vérifié auprès de la banque à la date de
référence. L'option exige un seul compte actif en euros inclus dans le calcul.

1. Saisir la date réelle du solde au format AAAA-MM-JJ. Elle doit correspondre
   à `--as-of` et ne peut pas être future. En l'absence de solde vérifiable
   pour ce jour, arrêter avec Ctrl+C.
2. Saisir le montant en euros sans espaces ni symbole, avec un point ou une
   virgule et au plus deux décimales. La saisie est masquée. Ne jamais le
   passer en argument, dans une commande, dans un fichier ou dans le chat.
3. Vérifier séparément `backup_status` et `status`. Le premier conserve
   `stale_balance`. Le second concerne uniquement la simulation. Le mode
   `synthetic_with_local_observation` indique que la date et le montant ont été
   remplacés ensemble avant la transformation en données fictives.

Cette opération ne met à jour ni la sauvegarde ni Flow. Elle ne récupère pas
les écritures manquantes et ne prouve aucun rapprochement. Les mêmes contrôles
de doublons et de périmètre restent actifs. Aucun solde utilisable pour une
décision personnelle ne peut être déduit de cette simulation.

### Limites avant intégration à l'accueil

Le calcul dépend de la qualité des catégories et des liens de rapprochement.
Les séries sans date de fin dans la base doivent être vérifiées sur tout
l'horizon. La comparaison ne valide pas les imports PDF ni la synchronisation
du solde. Aucune bascule de l'interface tant que les écarts et les cas bloqués
n'ont pas été examinés sur une copie autorisée représentative.
